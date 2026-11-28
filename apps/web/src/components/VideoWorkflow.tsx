import { useEffect, useRef, useState } from "react";

export function VideoWorkflow({
  onUpload,
  onExtract,
  onFrameReady,
  contentUrl,
  visibleLayers,
}: {
  onUpload: (file: File) => Promise<{ source_id: string; original_filename: string }>;
  onExtract: (sourceId: string, frameIndex: number) => Promise<{ source_id: string }>;
  onFrameReady: (sourceId: string) => Promise<void>;
  contentUrl?: (sourceId: string) => string;
  visibleLayers?: Record<string, boolean>;
}) {
  const [source, setSource] = useState<{ source_id: string; original_filename: string } | null>(
    null,
  );
  const [frame, setFrame] = useState<string | null>(null);
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    const command = (event: Event) => {
      const action = (event as CustomEvent<string>).detail;
      if (!video.current) return;
      if (action === "play") void video.current.play();
      else if (action === "pause") video.current.pause();
      else if (action === "previousFrame")
        video.current.currentTime = Math.max(0, video.current.currentTime - 1 / 25);
      else if (action === "nextFrame") video.current.currentTime += 1 / 25;
    };
    window.addEventListener("workbench-viewport-command", command);
    return () => window.removeEventListener("workbench-viewport-command", command);
  }, []);
  return (
    <section className="panel">
      <h3>Video-assisted source</h3>
      <label>
        MP4 source
        <input
          type="file"
          accept="video/mp4"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) void onUpload(file).then(setSource);
          }}
        />
      </label>
      {source && (
        <>
          <p>{source.original_filename} · stored with checksum and sanitized filename</p>
          {contentUrl && (
            <div className="video-viewport">
              <video
                ref={video}
                aria-label="Video playback"
                src={contentUrl(source.source_id)}
                controls
                preload="metadata"
              />
              <div className="overlay-legend" aria-label="Visible video overlays">
                {Object.entries(visibleLayers ?? {})
                  .filter(([, visible]) => visible)
                  .map(([layer]) => (
                    <span key={layer}>{layer}</span>
                  ))}
              </div>
              <label>
                Playback rate
                <select
                  defaultValue="1"
                  onChange={(event) => {
                    if (video.current) video.current.playbackRate = Number(event.target.value);
                  }}
                >
                  <option value="0.5">0.5×</option>
                  <option value="1">1×</option>
                  <option value="2">2×</option>
                </select>
              </label>
            </div>
          )}
          <button
            onClick={() =>
              void onExtract(source.source_id, 0).then(async (item) => {
                setFrame(item.source_id);
                await onFrameReady(item.source_id);
              })
            }
          >
            Extract reference frame
          </button>
        </>
      )}
      {frame && (
        <>
          <p>Reference frame ready: {frame}</p>
          {contentUrl && (
            <img
              className="reference-frame"
              src={contentUrl(frame)}
              alt="Selected reference frame"
            />
          )}
        </>
      )}
      <p>No YOLO or ByteTrack is run during upload, frame extraction, or scene editing.</p>
    </section>
  );
}
