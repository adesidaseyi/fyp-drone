import { useEffect, useState, type FormEvent } from "react";
import { useAuth } from "../context/AuthProvider";
import { deleteIdentity, enrolIdentity, getIdentities } from "../reactlib/api";
import type { IdentityRecord } from "../types/contracts";

const MIN_IMAGES = 5;

export function EnrolmentPanel() {
  const { token } = useAuth();
  const [identities, setIdentities] = useState<IdentityRecord[]>([]);
  const [name, setName] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [status, setStatus] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    getIdentities(token)
      .then(setIdentities)
      .catch(() => setStatus("Could not load identities."));
  }, [token]);

  // DashboardLayout only renders this panel for pilot/admin, who always
  // have a token by the time they're logged in — this guard (after the
  // hooks above, per the Rules of Hooks) is just for TypeScript's benefit.
  if (!token) return null;

  const refresh = () => {
    getIdentities(token)
      .then(setIdentities)
      .catch(() => setStatus("Could not load identities."));
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (files.length < MIN_IMAGES) {
      setStatus(`Select at least ${MIN_IMAGES} images.`);
      return;
    }
    try {
      const record = await enrolIdentity(name, files, token);
      setStatus(`Enrolled ${record.name}.`);
      setName("");
      setFiles([]);
      refresh();
    } catch (err) {
      setStatus(err instanceof Error ? err.message : "Enrolment failed.");
    }
  };

  const handleDelete = async (id: string) => {
    await deleteIdentity(id, token);
    refresh();
  };

  return (
    <div className="panel">
      <h3>Enrolment</h3>
      <form onSubmit={handleSubmit} className="enrolment-form">
        <input
          type="text"
          placeholder="Name"
          value={name}
          onChange={(event) => setName(event.target.value)}
          required
        />
        <input
          type="file"
          accept="image/*"
          multiple
          onChange={(event) => setFiles(Array.from(event.target.files ?? []))}
        />
        <button type="submit">Enrol ({files.length} images)</button>
      </form>
      {status && <p className="panel__status">{status}</p>}
      <ul className="panel__list">
        {identities.map((identity) => (
          <li key={identity.id}>
            {identity.name} ({identity.sample_count} samples)
            <button type="button" onClick={() => handleDelete(identity.id)}>
              Remove
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
