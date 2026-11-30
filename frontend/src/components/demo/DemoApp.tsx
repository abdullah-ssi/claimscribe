"use client";

import { useEffect, useMemo, useState } from "react";
import { sampleAudioUrl, type RunSource } from "@/lib/api";
import type { Patient } from "@/lib/types";
import { useRun } from "@/lib/useRun";
import { RunView } from "./RunView";
import { SetupPanel } from "./SetupPanel";

export function DemoApp() {
  const [source, setSource] = useState<RunSource | null>(null);
  const [patientId, setPatientId] = useState<string | null>(null);
  const [patient, setPatient] = useState<Patient | null>(null);
  const { view, start, resume, reset } = useRun();

  const upload = source?.kind === "upload" ? source.file : null;
  const uploadUrl = useMemo(() => (upload ? URL.createObjectURL(upload) : null), [upload]);
  useEffect(() => () => { if (uploadUrl) URL.revokeObjectURL(uploadUrl); }, [uploadUrl]);

  const audioUrl = source?.kind === "sample" ? sampleAudioUrl(source.name) : uploadUrl;

  function run(billed: Patient | null) {
    if (!source) return;
    setPatient(billed);
    window.scrollTo({ top: 0 });
    void start(source, billed?.patient_id ?? null);
  }

  if (view.phase === "idle") {
    return <SetupPanel source={source} onSource={setSource} patientId={patientId} onPatient={setPatientId}
                       uploadUrl={uploadUrl} onStart={run} />;
  }
  return <RunView view={view} audioUrl={audioUrl} source={source} patient={patient}
                  onResume={resume} onRetry={() => run(patient)} onReset={reset} />;
}
