"use client";

import { useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import type { OrganizationOption } from "@/components/admin/users/ProfileIdentityCard";

const collator = new Intl.Collator("fr", { sensitivity: "base" });

export default function OrganizationsPage() {
  const [organizations, setOrganizations] = useState<OrganizationOption[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [saveError, setSaveError] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const response = await api.get("/user/organizations");
        if (!cancelled) setOrganizations(response.organizations);
      } catch (error) {
        if (!cancelled) {
          setLoadError(error instanceof Error ? error.message : "Unable to load organizations.");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    void load();
    return () => { cancelled = true; };
  }, []);

  function resetForm() {
    setEditingId(null);
    setName("");
    setSaveError("");
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedName = name.trim();
    if (!trimmedName || saving) return;

    setSaving(true);
    setSaveError("");

    try {
      const payload = { name: trimmedName };
      const response = editingId
        ? await api.patch(`/user/organizations/${encodeURIComponent(editingId)}`, payload)
        : await api.post("/user/organizations", payload);
      const saved = { ID_ORGANIZATION: response.organization_id, NAME: response.name };

      setOrganizations((previous) =>
        editingId
          ? previous.map((organization) => organization.ID_ORGANIZATION === editingId ? saved : organization)
          : [...previous, saved],
      );
      resetForm();
    } catch (error) {
      setSaveError(error instanceof Error ? error.message : "Unable to save organization.");
    } finally {
      setSaving(false);
    }
  }

  const sorted = [...organizations].sort((left, right) => collator.compare(left.NAME, right.NAME));

  return (
    <div className="max-w-3xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-semibold">Organizations</h1>
        <Link href="/admin/users" className="text-sm text-ratecard-blue hover:underline">
          Back to Users
        </Link>
      </div>

      {loading ? (
        <p className="text-sm text-gray-500">Loading organizations…</p>
      ) : loadError ? (
        <p role="alert" className="text-sm text-red-600">{loadError}</p>
      ) : (
        <>
          <form onSubmit={save} className="space-y-3 rounded-xl border bg-white p-4">
            <label className="block space-y-2 text-sm font-medium">
              <span>{editingId ? "New organization name" : "Organization name"}</span>
              <input
                required
                maxLength={200}
                value={name}
                onChange={(event) => setName(event.target.value)}
                disabled={saving}
                className="w-full rounded-lg border px-3 py-2"
              />
            </label>
            <div className="flex flex-wrap gap-2">
              <button
                type="submit"
                disabled={saving || !name.trim()}
                className="rounded-lg bg-ratecard-blue px-4 py-2 text-sm text-white disabled:opacity-50"
              >
                {saving ? "Saving…" : editingId ? "Save name" : "Create organization"}
              </button>
              {editingId && (
                <button type="button" onClick={resetForm} disabled={saving} className="rounded-lg border px-4 py-2 text-sm">
                  Cancel
                </button>
              )}
            </div>
            {saveError && <p role="alert" className="text-sm text-red-600">{saveError}</p>}
          </form>

          <div className="rounded-xl border bg-white">
            {sorted.length ? (
              <ul className="divide-y">
                {sorted.map((organization) => (
                  <li key={organization.ID_ORGANIZATION} className="flex items-center justify-between gap-4 px-4 py-3">
                    <span className="break-words font-medium">{organization.NAME}</span>
                    <button
                      type="button"
                      disabled={saving}
                      aria-label={`Rename ${organization.NAME}`}
                      onClick={() => {
                        setEditingId(organization.ID_ORGANIZATION);
                        setName(organization.NAME);
                        setSaveError("");
                      }}
                      className="text-sm text-ratecard-blue hover:underline disabled:opacity-50"
                    >
                      Rename
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="p-4 text-sm text-gray-500">No organizations yet.</p>
            )}
          </div>
        </>
      )}
    </div>
  );
}
