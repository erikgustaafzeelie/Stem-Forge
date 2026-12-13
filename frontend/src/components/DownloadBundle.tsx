import { Archive } from "lucide-react";
import { apiUrl } from "../api/client";

interface DownloadBundleProps {
  jobId: string;
}

export function DownloadBundle({ jobId }: DownloadBundleProps) {
  return (
    <a
      href={apiUrl(`/api/v1/jobs/${jobId}/bundle`)}
      download
      className="inline-flex items-center gap-2 rounded-xl bg-[#00e5ff] px-4 py-2 text-sm font-semibold text-black transition-opacity hover:opacity-90"
    >
      <Archive className="h-4 w-4" />
      Download All Stems + MIDI (.ZIP)
    </a>
  );
}
