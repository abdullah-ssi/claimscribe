"use client";

import { useCallback, useReducer, useRef } from "react";
import { resumeRun, startRun, type RunSource } from "./api";
import { RAIL, STEP_TO_RAIL } from "./pipeline";
import type { Claim, Codes, Conversation, Decision, Insurance, Pause, RunEvent, RunState, SoapNote, StepKind,
  Transcript } from "./types";

export type RailStatus = "waiting" | "working" | "done" | "review" | "skipped";
export type CardKind = "transcript" | "conversation" | "soap" | "codes" | "insurance" | "claim";

export interface ToolEvent {
  id: number;
  step: string;
  tool: string;
  arguments: Record<string, unknown>;
  ok: boolean;
  at: number;
}

export interface RailState {
  status: RailStatus;
  startedAt?: number;
  endedAt?: number;
  runs: number;
  tools: number;
}

export type FeedItem =
  | { type: "card"; card: CardKind; updated: boolean; key: string }
  | { type: "decision"; decision: Decision; key: string };

export interface RunView {
  phase: "idle" | "running" | "paused" | "completed" | "stopped" | "error";
  rail: Record<string, RailState>;
  active: { step: string; rail: string; label: string; kind: StepKind; since: number } | null;
  ticker: ToolEvent[];
  feed: FeedItem[];
  outputs: {
    transcript?: Transcript;
    conversation?: Conversation;
    soap_note?: SoapNote;
    codes?: Codes;
    insurance?: Insurance;
    claim?: Claim;
    summary?: string | null;
  };
  state: RunState | null;
  pause: Pause | null;
  error: string | null;
  startedAt: number | null;
  finishedAt: number | null;
  resumes: number;
}

const STEP_CARD: Record<string, CardKind> = {
  transcribe: "transcript",
  label_speakers: "conversation",
  soap: "soap",
  coding: "codes",
  apply_code_review: "codes",
  apply_tests: "codes",
  insurance: "insurance",
  claim: "claim",
  self_pay: "claim",
};

function freshRail(): Record<string, RailState> {
  return Object.fromEntries(RAIL.map((item) => [item.id, { status: "waiting", runs: 0, tools: 0 } as RailState]));
}

export const initialView: RunView = {
  phase: "idle", rail: freshRail(), active: null, ticker: [], feed: [], outputs: {}, state: null, pause: null,
  error: null, startedAt: null, finishedAt: null, resumes: 0,
};

type Action =
  | { type: "start"; at: number }
  | { type: "resume" }
  | { type: "event"; event: RunEvent; at: number }
  | { type: "fail"; message: string; at: number }
  | { type: "reset" };

const railOf = (step: string) => STEP_TO_RAIL[step] ?? step;

function setRail(view: RunView, id: string, patch: Partial<RailState>): Record<string, RailState> {
  if (!view.rail[id]) return view.rail;
  return { ...view.rail, [id]: { ...view.rail[id], ...patch } };
}

function finish(view: RunView, at: number): Record<string, RailState> {
  return Object.fromEntries(Object.entries(view.rail).map(([id, rail]) => [
    id, rail.status === "waiting" ? { ...rail, status: "skipped" } : rail.status === "working" ? { ...rail, status: "done", endedAt: at } : rail,
  ]));
}

function applyEvent(view: RunView, event: RunEvent, at: number): RunView {
  switch (event.type) {
    case "step_started": {
      if (event.step === "pause") return view;
      const id = railOf(event.step);
      const rail = view.rail[id];
      return {
        ...view,
        rail: setRail(view, id, { status: "working", startedAt: at, endedAt: undefined, runs: (rail?.runs ?? 0) + 1 }),
        active: { step: event.step, rail: id, label: event.label, kind: event.kind, since: at },
        ticker: [],
      };
    }
    case "tool_call": {
      const id = railOf(event.step);
      return {
        ...view,
        rail: setRail(view, id, { tools: (view.rail[id]?.tools ?? 0) + 1 }),
        ticker: [...view.ticker, { id: (view.ticker.at(-1)?.id ?? 0) + 1, step: event.step, tool: event.tool, arguments: event.arguments, ok: event.ok, at }].slice(-12),
      };
    }
    case "decision":
      return { ...view, feed: [...view.feed, { type: "decision", decision: event.decision, key: `d${view.feed.length}` }] };
    case "step_completed": {
      if (event.step === "pause") return view;
      const id = railOf(event.step);
      const output = event.output ?? {};
      const outputs = { ...view.outputs };
      for (const key of ["transcript", "conversation", "soap_note", "codes", "insurance", "claim", "summary"] as const) {
        if (key in output) (outputs as Record<string, unknown>)[key] = output[key];
      }
      let feed = view.feed;
      const card = STEP_CARD[event.step];
      if (card) {
        const existing = feed.find((item) => item.type === "card" && item.card === card);
        feed = existing
          ? [...feed.filter((item) => item !== existing), { type: "card", card, updated: true, key: `${card}${feed.length}` }]
          : [...feed, { type: "card", card, updated: false, key: card }];
      }
      return { ...view, outputs, feed, rail: setRail(view, id, { status: "done", endedAt: at }), active: null };
    }
    case "paused": {
      const id = event.state.pause?.kind === "code_review" ? "code_review" : "claim_review";
      return { ...view, phase: "paused", state: event.state, pause: event.state.pause, active: null,
               rail: setRail(view, id, { status: "review" }) };
    }
    case "completed":
      return { ...view, phase: event.state.status === "stopped" ? "stopped" : "completed", state: event.state,
               pause: null, active: null, finishedAt: at, rail: finish(view, at),
               outputs: { ...view.outputs, summary: event.state.summary } };
    case "error":
      return { ...view, phase: "error", error: event.message, state: event.state, active: null, finishedAt: at };
  }
}

function reducer(view: RunView, action: Action): RunView {
  switch (action.type) {
    case "start":
      return { ...initialView, rail: freshRail(), phase: "running", startedAt: action.at };
    case "resume":
      return { ...view, phase: "running", pause: null, resumes: view.resumes + 1 };
    case "event":
      return applyEvent(view, action.event, action.at);
    case "fail":
      return { ...view, phase: "error", error: action.message, active: null, finishedAt: action.at };
    case "reset":
      return { ...initialView, rail: freshRail() };
  }
}

export function useRun() {
  const [view, dispatch] = useReducer(reducer, initialView);
  const controller = useRef<AbortController | null>(null);

  const onEvent = useCallback((event: RunEvent) => dispatch({ type: "event", event, at: Date.now() }), []);

  const run = useCallback(async (task: (signal: AbortSignal) => Promise<void>) => {
    controller.current?.abort();
    const abort = new AbortController();
    controller.current = abort;
    try {
      await task(abort.signal);
    } catch (error) {
      if (!abort.signal.aborted) dispatch({ type: "fail", message: (error as Error).message, at: Date.now() });
    }
  }, []);

  const start = useCallback((source: RunSource, patientId: string | null) => {
    dispatch({ type: "start", at: Date.now() });
    return run((signal) => startRun(source, patientId, onEvent, signal));
  }, [onEvent, run]);

  const resume = useCallback((state: RunState, answer: Record<string, unknown>) => {
    dispatch({ type: "resume" });
    return run((signal) => resumeRun(state, answer, onEvent, signal));
  }, [onEvent, run]);

  const reset = useCallback(() => {
    controller.current?.abort();
    dispatch({ type: "reset" });
  }, []);

  return { view, start, resume, reset };
}
