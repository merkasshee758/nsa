import { useState } from "react";
import { buttonClass, Select } from "../ui";
import type { ListingDetail } from "../types";

type Photos = ListingDetail["photos"];
type Send = (method: string, url: string, body?: unknown, what?: string) => Promise<boolean>;

// Photos linked to this listing. Only photos marked "allowed for launch" count towards the score and are exported.
export function PhotosCard(props: { photos: Photos; base: string; send: Send }) {
  const { photos, base, send } = props;
  const [links, setLinks] = useState("");
  const [adding, setAdding] = useState(false);

  const add = async () => {
    const urls = links.split("\n").map((line) => line.trim()).filter(Boolean);
    setAdding(true);
    const saved = await send("POST", `${base}/photos`, { urls }, "photo");
    setAdding(false);
    if (saved) setLinks("");
  };

  return (
    <>
      <div className="mb-4">
        <label className="block text-sm font-medium text-ink-2" htmlFor="photo-links">
          Photo links, one per line (https only)
        </label>
        <textarea
          id="photo-links"
          className="mt-1 w-full rounded-sm border border-line p-2 text-sm"
          rows={3}
          value={links}
          onChange={(event) => setLinks(event.target.value)}
        />
        <button className={`${buttonClass("primary")} mt-2`} disabled={adding || !links.trim()} onClick={() => void add()}>
          {adding ? "Adding…" : "Add photos"}
        </button>
      </div>

      {photos.length === 0 && <p className="text-sm text-muted">No photos yet.</p>}
      <ul className="space-y-3">
        {photos.map((photo) => (
          <li key={photo.id} className="flex flex-wrap items-center gap-4 rounded-sm border border-line p-3">
            <img src={photo.url} alt={photo.name} className="h-16 w-24 rounded object-cover bg-track" />
            <div className="min-w-0 flex-1">
              <p className="font-medium text-ink">
                {photo.name} {photo.cover && <span className="ml-2 rounded bg-success-soft px-2 py-1 text-xs text-success">Cover</span>}
              </p>
              <p className="truncate text-xs text-muted">{photo.url}</p>
            </div>
            <label className="text-sm">
              Permission{" "}
              <Select
                aria-label={`Permission for ${photo.name}`}
                className="rounded border p-1"
                value={photo.permission ?? ""}
                onChange={(event) =>
                  void send("PATCH", `${base}/photos/${photo.id}`, { permission: event.target.value }, "photo")
                }
              >
                <option value="" disabled>
                  Not set
                </option>
                <option value="allowed">Allowed for launch</option>
                <option value="not_allowed">Not allowed</option>
              </Select>
            </label>
            <button
              className={buttonClass("secondary")}
              disabled={photo.cover}
              onClick={() => void send("PATCH", `${base}/photos/${photo.id}`, { cover: true }, "photo cover")}
            >
              Set as cover
            </button>
            <button className={buttonClass("secondary")} onClick={() => void send("DELETE", `${base}/photos/${photo.id}`, undefined, "photo")}>
              Remove
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}
