"""FastAPI app: interview routes, resume upload (Resume mode), voice routes, and
optional accounts with saved profiles and past interviews (only with MongoDB)."""
from __future__ import annotations

import asyncio
import dataclasses
import logging
import time
from typing import Callable, Literal

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import db
from .auth import (
    COOKIE_MAX_AGE, COOKIE_NAME, MAX_PASSWORD, MIN_PASSWORD, LoginLimiter, current_user,
    hash_password, normalise_email, require_repos, require_user, valid_email, verify_password,
)
from .config import Settings, get_settings
from .db import DuplicateEmail, Repos, User
from .interview.evaluator import Evaluator
from .interview.interviewer import Interviewer
from .interview.journey import JourneyBuilder
from .interview.models import Journey, Report
from .interview.profile import CandidateProfile, profile_text
from .interview.report import Reporter
from .interview.stored_profile import StoredProfile
from .interview.session import InterviewSession, SessionClosed, SessionNotDone
from .llm import LLM, LLMError, LangChainAdapter
from .question_bank import QuestionBank, ReferenceBlock
from .resume.extract import MAX_BYTES, ResumeFileError, extract_text, redact
from .resume.parse import Resume, ResumeParseError, ResumeParser, from_client
from .resume.plan import TechnicalReference, build_resume_block
from .resume.store import ResumeStore
from .security import (
    API_HEADERS, MemoryHitStore, RateLimiter, audit, client_ip, is_local, origin_allowed, setup_audit_log,
    short_hash,
)
from .store import Loaded, SessionConflict, SessionStore
from .voice import DeepgramVoice, VoiceError, VoiceProvider

LLMTriplet = tuple[LLM, LLM, LLM]  # interviewer, evaluator, reporter

_RETRY_MESSAGE = "The interviewer is having trouble responding. Please send your answer again."
_CONFLICT_MESSAGE = "Your last answer is still being handled. Please wait a moment and try again."


class StartRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    company: str = Field(min_length=1, max_length=80)
    role: str = Field(min_length=1, max_length=80)
    level: str = Field(min_length=1, max_length=40)
    mode: Literal["behavioral", "resume"] = "behavioral"
    resume_id: str | None = None  # resume mode: an upload kept in this server's memory
    resume: Resume | None = None  # resume mode: the parsed resume the upload returned (any server)
    item_ids: list[str] = Field(default_factory=list, max_length=20)  # resume items to cover, in order
    mix: Literal["technical", "balanced", "behavioral"] = "balanced"
    profile: CandidateProfile | None = None  # optional background for Alex and the evaluator


class Credentials(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=MAX_PASSWORD)


class ProfileBody(BaseModel):
    profile: StoredProfile


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class AnswerRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=4000)


def default_llms(settings: Settings) -> LLMTriplet:
    """Real adapters. Swap models by changing env vars only."""
    return (
        LangChainAdapter(settings.interviewer_model, settings.interviewer_temperature,
                         api_key=settings.interviewer_api_key, name="interviewer"),
        LangChainAdapter(settings.evaluator_model, settings.evaluator_temperature,  # type: ignore[arg-type]
                         api_key=settings.evaluator_api_key, name="evaluator"),
        LangChainAdapter(settings.report_model, settings.report_temperature,  # type: ignore[arg-type]
                         api_key=settings.evaluator_api_key, name="reporter"),
    )


def default_voice(settings: Settings) -> VoiceProvider | None:
    """Deepgram when a key is set, otherwise voice is off."""
    if not settings.deepgram_api_key:
        return None
    return DeepgramVoice(
        settings.deepgram_api_key,
        base_url=settings.deepgram_base_url,
        stt_model=settings.stt_model,
        stt_language=settings.stt_language,
        tts_model=settings.tts_model,
    )


def build_session(
    *,
    settings: Settings,
    block: ReferenceBlock,
    llms: LLMTriplet,
    name: str,
    clock: Callable[[], float],
    persist: Callable[[InterviewSession], None],
    journey_llm: LLM | Callable[[], LLM] | None = None,
    session_id: str | None = None,
) -> InterviewSession:
    interviewer_llm, evaluator_llm, report_llm = llms
    return InterviewSession(
        candidate_name=name,
        company=block.company,
        role=block.role,
        level=block.level,
        interviewer=Interviewer(interviewer_llm, name, block),
        evaluator=Evaluator(evaluator_llm, block),
        reporter=Reporter(report_llm, settings.pass_threshold, block.level_title, block.mode),
        block=block,
        settings=settings,
        clock=clock,
        persist=persist,
        journey_builder=JourneyBuilder(journey_llm),
        session_id=session_id,
    )


def create_app(
    settings: Settings | None = None,
    *,
    bank: QuestionBank | None = None,
    llm_factory: Callable[[Settings], LLMTriplet] = default_llms,
    clock: Callable[[], float] = time.time,
    voice: VoiceProvider | None = None,
    resume_llm: LLM | None = None,
    tech: TechnicalReference | None = None,
    journey_llm: LLM | None = None,
    repos: Repos | None = None,
    login_limiter: LoginLimiter | None = None,
    rate_limiter: RateLimiter | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    repos = repos if repos is not None else db.connect(settings)  # None: no accounts, JSON files
    setup_audit_log()
    # Rate-limit counts: in MongoDB when configured, so every server instance shares them.
    hits = repos.hits if repos is not None else MemoryHitStore()
    limiter = login_limiter or LoginLimiter(store=hits)
    rate = rate_limiter or RateLimiter(hits)
    trust_proxy = settings.trusts_proxy
    if settings.vercel and repos is None:
        logging.getLogger("app").warning(
            "Running on Vercel without MONGODB_URI: interviews in progress live in one instance's "
            "memory and can be lost between turns, and rate limits are per instance. "
            "Set MONGODB_URI (see steps_mongo.md)."
        )
    voice = voice or default_voice(settings)
    bank = bank or QuestionBank.from_file(settings.reference_file, settings.behavioral_bank_file)
    tech = tech or TechnicalReference.from_file(settings.technical_reference_file)
    def rebuild(doc: dict) -> InterviewSession:
        """A live interview loaded from MongoDB, with fresh model clients."""
        owner = doc.get("owner_id")
        session = build_session(
            settings=settings, block=InterviewSession.block_from_snapshot(doc), llms=llm_factory(settings),
            name=doc["candidate_name"], clock=clock, persist=lambda s: store.save(s, owner_id=owner),
            journey_llm=journey_model, session_id=doc["session_id"],
        )
        session.restore(doc)
        return session

    # With MongoDB, live interviews are kept there so every server instance can serve them.
    store = SessionStore(settings.sessions_dir, repos.interviews if repos else None,
                         live=repos.live if repos else None, rebuild=rebuild)
    resumes = ResumeStore(clock)  # in memory only, never written to disk
    parser_box: list[ResumeParser] = []  # built on first upload, so tests need no provider

    # Names the nodes of the path map. Built on first use, so tests need no provider.
    journey_box: list[LLM] = [journey_llm] if journey_llm else []

    def journey_model() -> LLM:
        if not journey_box:
            journey_box.append(LangChainAdapter(settings.report_model, settings.report_temperature,  # type: ignore[arg-type]
                                                api_key=settings.evaluator_api_key, name="journey"))
        return journey_box[0]

    def parser() -> ResumeParser:
        if not parser_box:
            parser_box.append(ResumeParser(resume_llm or LangChainAdapter(settings.resume_model, 0.0, api_key=settings.evaluator_api_key, name="resume_parser")))  # type: ignore[arg-type]
        return parser_box[0]

    docs = settings.api_docs
    app = FastAPI(
        title="AI Interview",
        docs_url="/api/docs" if docs else None, redoc_url=None,
        openapi_url="/api/openapi.json" if docs else None,
    )
    app.state.repos = repos
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,  # exact origins only, never "*"
        allow_credentials=True,  # the sign-in cookie
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Content-Type"],
    )

    @app.middleware("http")
    async def guard(request: Request, call_next):
        """Refuse state-changing requests from other sites; add security headers."""
        host = request.headers.get("host")
        if trust_proxy:
            host = request.headers.get("x-forwarded-host", host)
        origin = request.headers.get("origin")
        if not origin_allowed(request.method, origin, request.headers.get("sec-fetch-site"),
                              host, settings.cors_origins):
            audit("origin_blocked", origin=origin, path=request.url.path, ip=client_ip(request, trust_proxy))
            response = JSONResponse({"detail": "This request came from another site."}, status_code=403)
        else:
            response = await call_next(request)
        for name, value in API_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    def limit(bucket: str):
        """Dependency: per-IP rate limit for one kind of request."""
        def check(request: Request) -> None:
            rate.check(bucket, request, trust_proxy)
        return Depends(check)

    async def open_session(session_id: str, request: Request) -> Loaded:
        """A live interview. One started while signed in opens only for that account."""
        loaded = await asyncio.to_thread(store.load, session_id)
        if loaded is None:
            raise HTTPException(404, "Session not found")
        if loaded.owner_id is not None:
            user = await current_user(request)
            if user is None or user.id != loaded.owner_id:
                raise HTTPException(404, "Session not found")
        return loaded

    async def commit(loaded: Loaded) -> None:
        try:
            await asyncio.to_thread(store.commit, loaded)
        except SessionConflict:
            raise HTTPException(503, _CONFLICT_MESSAGE) from None

    @app.get("/api/companies")
    def companies() -> dict:
        return {"companies": bank.companies(), "voice": voice is not None, "accounts": repos is not None}

    # ---- accounts (only with MongoDB) -----------------------------------

    def secure_cookie(request: Request) -> bool:
        if settings.cookie_secure is not None:
            return settings.cookie_secure
        return not is_local(request)  # plain http only works for local development

    def sign_in(request: Request, response: Response, accounts: Repos, user: User) -> dict:
        token = accounts.auth_sessions.create(user.id)
        response.set_cookie(
            COOKIE_NAME, token, max_age=COOKIE_MAX_AGE, path="/", httponly=True,
            samesite="lax", secure=secure_cookie(request),
        )
        return {"user": user.public()}

    def signed_out(request: Request) -> Response:
        response = Response(status_code=204)
        response.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="lax", secure=secure_cookie(request))
        return response

    @app.post("/api/auth/signup", status_code=201, dependencies=[limit("signup")])
    async def signup(req: Credentials, request: Request, response: Response,
                     accounts: Repos = Depends(require_repos)) -> dict:
        email = normalise_email(req.email)
        if not valid_email(email):
            raise HTTPException(400, "Please enter a valid email.")
        if len(req.password) < MIN_PASSWORD:
            raise HTTPException(400, f"Use at least {MIN_PASSWORD} characters for your password.")
        password_hash = await asyncio.to_thread(hash_password, req.password)
        ip = client_ip(request, trust_proxy)
        try:
            user = await asyncio.to_thread(accounts.users.create, email, password_hash)
        except DuplicateEmail:
            audit("signup_duplicate", email=short_hash(email), ip=ip)
            raise HTTPException(409, "An account with this email already exists.") from None
        audit("signup", user=user.id, ip=ip)
        return await asyncio.to_thread(sign_in, request, response, accounts, user)

    @app.post("/api/auth/login", dependencies=[limit("login")])
    async def login(req: Credentials, request: Request, response: Response,
                    accounts: Repos = Depends(require_repos)) -> dict:
        email = normalise_email(req.email)
        ip = client_ip(request, trust_proxy)
        if await asyncio.to_thread(limiter.blocked, email, ip):
            audit("login_blocked", email=short_hash(email), ip=ip)
            raise HTTPException(429, "Too many tries. Please wait 15 minutes and try again.")
        user = await asyncio.to_thread(accounts.users.by_email, email)
        ok = await asyncio.to_thread(verify_password, user.password_hash if user else None, req.password)
        if user is None or not ok:
            await asyncio.to_thread(limiter.fail, email, ip)
            audit("login_failed", email=short_hash(email), ip=ip)
            raise HTTPException(401, "Email or password is wrong.")
        await asyncio.to_thread(limiter.reset, email)
        audit("login", user=user.id, ip=ip)
        return await asyncio.to_thread(sign_in, request, response, accounts, user)

    @app.post("/api/auth/logout", status_code=204)
    async def logout(request: Request) -> Response:
        token = request.cookies.get(COOKIE_NAME)
        if repos is not None and token:
            await asyncio.to_thread(repos.auth_sessions.delete, token)
            audit("logout", ip=client_ip(request, trust_proxy))
        return signed_out(request)

    @app.post("/api/auth/logout-all", status_code=204)
    async def logout_all(request: Request, user: User = Depends(require_user)) -> Response:
        """Sign out on every device, e.g. after a lost laptop."""
        assert repos is not None
        await asyncio.to_thread(repos.auth_sessions.delete_for_user, user.id)
        audit("logout_all", user=user.id, ip=client_ip(request, trust_proxy))
        return signed_out(request)

    @app.get("/api/auth/me")
    async def me(user: User | None = Depends(current_user)) -> dict:
        return {"user": user.public() if user else None}

    @app.get("/api/me/profile")
    async def get_profile(user: User = Depends(require_user)) -> dict:
        assert repos is not None
        return {"profile": await asyncio.to_thread(repos.profiles.get, user.id)}

    @app.put("/api/me/profile")
    async def put_profile(body: ProfileBody, user: User = Depends(require_user)) -> dict:
        assert repos is not None
        profile = body.profile.stored()
        await asyncio.to_thread(repos.profiles.put, user.id, profile)
        return {"profile": profile}

    @app.get("/api/me/interviews")
    async def my_interviews(user: User = Depends(require_user)) -> dict:
        assert repos is not None
        return {"interviews": await asyncio.to_thread(repos.interviews.list_for, user.id)}

    @app.get("/api/me/interviews/{session_id}")
    async def my_interview(session_id: str, user: User = Depends(require_user)) -> dict:
        """A saved interview as stored: no model call, so it works after a restart."""
        assert repos is not None
        doc = await asyncio.to_thread(repos.interviews.get_for, user.id, session_id)
        if doc is None:
            raise HTTPException(404, "We couldn't find that interview.")
        keys = ("session_id", "company", "role_title", "level", "mode", "started_at", "done",
                "end_reason", "candidate_name", "transcript", "report", "journey")
        return {k: doc.get(k) for k in keys} | {"warnings": doc.get("warnings", 0)}

    # ---- interviews --------------------------------------------------------

    @app.post("/api/resume", dependencies=[limit("resume")])
    async def upload_resume(file: UploadFile = File(...)) -> dict:
        data = await file.read(MAX_BYTES + 1)
        try:
            text = await asyncio.to_thread(extract_text, data)
            resume = await asyncio.to_thread(parser().parse, redact(text))
        except ResumeFileError as exc:
            raise HTTPException(exc.status, str(exc)) from None
        except ResumeParseError as exc:
            raise HTTPException(422, f"{exc} Try another file.") from None
        except LLMError:
            raise HTTPException(503, "Reading resumes is unavailable right now. Please try again.") from None
        return {"resume_id": resumes.put(resume), "resume": resume.model_dump()}

    @app.post("/api/sessions", dependencies=[limit("start")])
    async def start_session(req: StartRequest, user: User | None = Depends(current_user)) -> dict:
        found = bank.resolve(req.company, req.role, req.level)
        if found is None:
            raise HTTPException(422, "Unknown company, role or level")
        if req.mode == "resume":
            try:
                resume = from_client(req.resume) if req.resume else resumes.get(req.resume_id or "")
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            if resume is None:
                raise HTTPException(422, "Your resume has expired. Please upload it again.")
            company, role, level = found
            block = build_resume_block(
                resume, req.item_ids, company=company, role=role, level=level, mix=req.mix, tech=tech, bank=bank
            )
            if block is None:
                raise HTTPException(422, "Choose at least one item from your resume.")
        else:
            block = bank.block(req.company, req.role, req.level)
        if block is None:
            raise HTTPException(422, "Unknown company, role or level")
        background = profile_text(req.profile)
        if background:
            block = dataclasses.replace(block, profile=background)
        session = build_session(
            settings=settings, block=block, llms=llm_factory(settings), name=req.name,
            clock=clock, persist=store.save, journey_llm=journey_model,
        )
        try:
            reply = await asyncio.to_thread(session.start)
        except LLMError:
            raise HTTPException(503, _RETRY_MESSAGE) from None
        await asyncio.to_thread(store.add, session, user.id if user else None)
        return {
            "session_id": session.session_id, "voice": voice is not None,
            "role_title": block.role_title, **reply.model_dump(),
        }

    @app.post("/api/sessions/{session_id}/answer", dependencies=[limit("answer")])
    async def answer(session_id: str, req: AnswerRequest, request: Request) -> dict:
        async with store.lock(session_id):
            loaded = await open_session(session_id, request)
            try:
                reply = await asyncio.to_thread(loaded.session.answer, req.text)
            except SessionClosed:
                raise HTTPException(409, "This interview is already finished") from None
            except LLMError:
                raise HTTPException(503, _RETRY_MESSAGE) from None
            await commit(loaded)
        if reply.warning:  # session id only, never the candidate's words
            audit("conduct_warning", session=session_id, warning=reply.warning)
        elif reply.end_reason == "conduct":
            audit("conduct_terminated", session=session_id)
        return reply.model_dump()

    @app.post("/api/sessions/{session_id}/voice/token", dependencies=[limit("voice_token")])
    async def voice_token(session_id: str, request: Request) -> dict:
        session = (await open_session(session_id, request)).session
        if session.done:
            raise HTTPException(409, "This interview is already finished")
        if voice is None:
            raise HTTPException(503, "Voice input isn't set up on the server.")
        try:
            access = await asyncio.to_thread(voice.listen_access)
        except VoiceError:
            raise HTTPException(503, "Voice input is unavailable right now.") from None
        return {
            "token": access.token,
            "url": access.url,
            "expires_in": access.expires_in,
            "silence_ms": settings.voice_silence_ms,
        }

    @app.post("/api/sessions/{session_id}/voice/speak", dependencies=[limit("voice_speak")])
    async def voice_speak(session_id: str, req: SpeakRequest, request: Request) -> Response:
        session = (await open_session(session_id, request)).session
        # Only the interviewer's own words, so this is not a free text-to-speech service.
        if not session.interviewer_said(req.text):
            raise HTTPException(422, "That text was not said in this interview")
        if voice is None:
            raise HTTPException(503, "Voice output isn't set up on the server.")
        try:
            audio, mime = await asyncio.to_thread(voice.speak, req.text)
        except VoiceError:
            raise HTTPException(503, "Voice output is unavailable right now.") from None
        return Response(content=audio, media_type=mime)

    @app.post("/api/sessions/{session_id}/end")
    async def end_session(session_id: str, request: Request) -> dict:
        """The candidate ends early: feedback covers the answers so far."""
        async with store.lock(session_id):  # waits for an answer still being graded
            loaded = await open_session(session_id, request)
            reply = await asyncio.to_thread(loaded.session.end)  # saving may reach MongoDB
            await commit(loaded)
        return reply.model_dump()

    @app.get("/api/sessions/{session_id}/report", dependencies=[limit("report")])
    async def get_report(session_id: str, request: Request) -> Report:
        async with store.lock(session_id):
            loaded = await open_session(session_id, request)
            try:
                report = await asyncio.to_thread(loaded.session.report)
            except SessionNotDone:
                raise HTTPException(409, "The interview is not finished yet") from None
            except LLMError:
                raise HTTPException(503, "Could not write the feedback right now. Please try again.") from None
            await asyncio.to_thread(store.commit_result, loaded, "report")
            return report

    @app.get("/api/sessions/{session_id}/journey", dependencies=[limit("report")])
    async def get_journey(session_id: str, request: Request) -> Journey:
        # Its own lock: the path map is built alongside the feedback, not after it.
        async with store.lock(f"{session_id}:journey"):
            loaded = await open_session(session_id, request)
            try:
                journey = await asyncio.to_thread(loaded.session.journey)
            except SessionNotDone:
                raise HTTPException(409, "The interview is not finished yet") from None
            await asyncio.to_thread(store.commit_result, loaded, "journey")
            return journey

    return app


app = create_app()
