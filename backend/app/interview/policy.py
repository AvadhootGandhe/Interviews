"""Decides the next step after each answer. Pure: no I/O, no clock reads.

Order: close (candidate's questions answered, or time up) -> the candidate asks to end
-> conduct (warning, or terminate at the strike limit) -> "any questions?" -> final
question -> can't answer (one easier version, then move on) -> minimum follow-up ->
follow-up on a weak answer -> derived question -> next main question.
"""
from __future__ import annotations

from dataclasses import dataclass

from .models import Action, Evaluation


@dataclass(frozen=True)
class PolicyState:
    started_at: float
    total_seconds: float
    final_window_seconds: float
    pass_threshold: float
    max_follow_ups: int
    max_derived_chain: int
    follow_ups_used: int  # on the current root question
    derived_chain: int  # derived questions in a row
    final_asked: bool
    min_follow_ups: int = 0  # probes every main question gets, even after a strong answer
    is_main: bool = False  # the answer is to a main (bank) question, not intro or a probe
    candidate_asked: bool = False  # "any questions for me?" already asked
    strikes: int = 0  # conduct warnings already given
    max_strikes: int = 3  # the offence that reaches this ends the interview
    source: str = ""  # where the current question came from (intro, bank, follow_up, ...)
    simplified: bool = False  # the current question already had its easier version


_MAIN_LIKE = ("intro", "bank", "own", "derived")


def is_weak(ev: Evaluation, pass_threshold: float) -> bool:
    if ev.degraded:  # failed evaluation: never punish the candidate for it
        return False
    return ev.off_topic or ev.average < pass_threshold


def next_step(s: PolicyState, ev: Evaluation, now: float) -> Action:
    remaining = s.total_seconds - (now - s.started_at)

    if s.candidate_asked or remaining <= 0:
        return Action.CLOSE

    if ev.wants_to_end and not ev.degraded:
        return Action.END_REQUESTED

    # Conduct is a moderation flag, not a grade. A failed evaluation never strikes.
    if ev.conduct != "ok" and not ev.degraded:
        return Action.TERMINATE if s.strikes + 1 >= s.max_strikes else Action.WARNING

    if s.final_asked:
        return Action.CANDIDATE_QUESTIONS

    if remaining <= s.final_window_seconds:
        return Action.FINAL_QUESTION

    # "I don't know" / "never happened to me": one easier version of a main question,
    # then move on. Never push on a probe they can't answer.
    if ev.cannot_answer and not ev.degraded:
        if s.source in _MAIN_LIKE and not s.simplified:
            return Action.SIMPLIFY
        return Action.MOVE_ON

    if s.is_main and s.follow_ups_used < s.min_follow_ups:
        return Action.FOLLOW_UP  # a real interviewer always probes the story at least once

    if is_weak(ev, s.pass_threshold) and s.follow_ups_used < s.max_follow_ups:
        return Action.FOLLOW_UP

    if ev.derived_question and s.derived_chain < s.max_derived_chain:
        return Action.DERIVED_QUESTION

    return Action.NEXT_BANK_QUESTION
