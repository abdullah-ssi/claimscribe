"use client";

import { useRef, useState, type ReactNode } from "react";
import { AudioLines } from "lucide-react";
import { clock } from "@/lib/format";
import { WHY } from "@/lib/pipeline";
import type { Transcript } from "@/lib/types";
import { ResultCard } from "../ui";

export function TranscriptCard({ transcript, audioUrl, meta, updated }: {
  transcript: Transcript; audioUrl: string | null; meta?: ReactNode; updated?: boolean;
}) {
  const audio = useRef<HTMLAudioElement | null>(null);
  const [time, setTime] = useState(-1);
  const words = transcript.text.split(/\s+/).filter(Boolean).length;

  function seek(seconds: number) {
    if (!audio.current) return;
    audio.current.currentTime = seconds;
    void audio.current.play();
  }

  return (
    <ResultCard icon={AudioLines} title="Transcript" agent="Transcription agent" why={WHY.transcript} meta={meta} updated={updated}>
      <div className="mb-5 flex flex-wrap items-center gap-x-6 gap-y-1 text-sm text-slate-500">
        <span><b className="font-semibold text-slate-800">{clock(transcript.duration)}</b> of audio</span>
        <span><b className="font-semibold text-slate-800">{words}</b> words</span>
      </div>
      {audioUrl && (
        <audio ref={audio} controls src={audioUrl} className="mb-5 h-10 w-full"
               onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)} />
      )}
      <div className="max-h-72 space-y-1 overflow-y-auto rounded-xl border border-slate-100 bg-slate-50/50 p-3 scrollbar-thin">
        {transcript.segments.map((segment, index) => {
          const current = time >= segment.start && time < segment.end;
          return (
            <button key={index} onClick={() => seek(segment.start)} title="Play from here"
                    className={`flex w-full gap-3 rounded-lg px-3 py-1.5 text-left text-sm transition ${current ? "bg-brand-100 text-brand-900" : "text-slate-700 hover:bg-white"}`}>
              <span className={`w-10 shrink-0 pt-px font-mono text-xs tabular-nums ${current ? "text-brand-700" : "text-slate-400"}`}>{clock(segment.start)}</span>
              <span className="leading-relaxed">{segment.text}</span>
            </button>
          );
        })}
      </div>
      {audioUrl && <p className="mt-3 text-xs text-slate-400">Click any line to hear that moment.</p>}
    </ResultCard>
  );
}
