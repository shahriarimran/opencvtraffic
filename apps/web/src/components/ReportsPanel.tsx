import { useState } from "react";

const formats = ["html", "json", "yaml", "csv", "xlsx", "png"] as const;

export function ReportsPanel({
  onGenerate,
}: {
  onGenerate: (formats: string[]) => Promise<{ export_id: string; files: string[] }>;
}) {
  const [selected, setSelected] = useState<string[]>(["html", "json", "csv", "png"]);
  const [report, setReport] = useState<{ export_id: string; files: string[] } | null>(null);
  return (
    <section>
      <div className="page-heading">
        <div>
          <div className="eyebrow">Preliminary engineering evidence package</div>
          <h2>Reports and exports</h2>
        </div>
        <button onClick={() => void onGenerate(selected).then(setReport)}>Generate report</button>
      </div>
      <div className="notice warning">
        Reports are preliminary and do not claim certified design approval. PDF is unavailable
        because no PDF renderer is configured.
      </div>
      <fieldset className="panel">
        <legend>Export formats</legend>
        {formats.map((format) => (
          <label className="radio" key={format}>
            <input
              type="checkbox"
              checked={selected.includes(format)}
              onChange={(event) =>
                setSelected((current) =>
                  event.target.checked
                    ? [...current, format]
                    : current.filter((item) => item !== format),
                )
              }
            />
            {format.toUpperCase()}
          </label>
        ))}
      </fieldset>
      {report && (
        <div className="panel">
          <h3>Export {report.export_id}</h3>
          <ul>
            {report.files.map((file) => (
              <li key={file}>
                <a href={file} target="_blank" rel="noreferrer">
                  {file.split("/").at(-1)}
                </a>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
