import { AudioLines, Brain, FileText, Receipt, ShieldCheck, Tags, Users, type LucideIcon } from "lucide-react";

export const RAIL_ICONS: Record<string, LucideIcon> = {
  transcribe: AudioLines,
  label_speakers: Users,
  soap: FileText,
  coding: Tags,
  insurance: ShieldCheck,
  claim: Receipt,
};

export const DEFAULT_ICON = Brain;
