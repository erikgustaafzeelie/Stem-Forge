import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { UploadZone } from "../src/components/UploadZone";
import { JobProgress } from "../src/components/JobProgress";

describe("UploadZone", () => {
  it("rejects unsupported file extensions client-side", () => {
    const onSelect = vi.fn();
    render(
      <UploadZone
        onFileSelected={onSelect}
        isUploading={false}
        uploadProgress={null}
        error={null}
      />
    );

    const input = screen.getByTestId("file-upload-input") as HTMLInputElement;
    const badFile = new File(["hello"], "document.pdf", { type: "application/pdf" });
    fireEvent.change(input, { target: { files: [badFile] } });

    expect(onSelect).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent(/Unsupported format/i);
  });

  it("accepts valid WAV files and invokes onFileSelected", () => {
    const onSelect = vi.fn();
    render(
      <UploadZone
        onFileSelected={onSelect}
        isUploading={false}
        uploadProgress={null}
        error={null}
      />
    );

    const input = screen.getByTestId("file-upload-input") as HTMLInputElement;
    const goodFile = new File(["RIFF"], "song.wav", { type: "audio/wav" });
    fireEvent.change(input, { target: { files: [goodFile] } });

    expect(onSelect).toHaveBeenCalledTimes(1);
    expect(onSelect).toHaveBeenCalledWith(goodFile);
  });
});

describe("JobProgress", () => {
  it("renders progress stage, percentage, and cancel action", () => {
    const onCancel = vi.fn();
    render(
      <JobProgress
        filename="midnight_groove.flac"
        status="processing"
        progress={68}
        stage="Generating MIDI: bass_guitar"
        queuePosition={null}
        connected={true}
        onCancel={onCancel}
      />
    );

    expect(screen.getByText("midnight_groove.flac")).toBeInTheDocument();
    expect(screen.getByText("Generating MIDI: bass_guitar")).toBeInTheDocument();
    expect(screen.getByText("68%")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /cancel/i }));
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("renders error state clearly", () => {
    render(
      <JobProgress
        filename="broken.mp3"
        status="error"
        progress={12}
        stage="Error"
        queuePosition={null}
        connected={false}
        errorMessage="Model weights missing"
        onCancel={vi.fn()}
      />
    );

    expect(screen.getByRole("alert")).toHaveTextContent("Model weights missing");
  });
});
