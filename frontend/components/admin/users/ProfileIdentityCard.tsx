"use client";

import CardSection from "@/components/ui/CardSection";

export type OrganizationOption = {
  ID_ORGANIZATION: string;
  NAME: string;
};

type Props = {
  email: string;
  setEmail: (value: string) => void;
  displayName: string;
  setDisplayName: (value: string) => void;
  name: string;
  setName: (value: string) => void;
  description: string;
  setDescription: (value: string) => void;
  emailDisabled?: boolean;
  company: string | null;
  organizationId: string;
  setOrganizationId: (value: string) => void;
  organizations: OrganizationOption[];
  organizationStatus: "loading" | "ready" | "error";
  defaultsToGetCurator: boolean;
};

const fieldClass = "w-full rounded-lg border px-3 py-2";

export default function ProfileIdentityCard({
  email,
  setEmail,
  displayName,
  setDisplayName,
  name,
  setName,
  description,
  setDescription,
  emailDisabled = false,
  company,
  organizationId,
  setOrganizationId,
  organizations,
  organizationStatus,
  defaultsToGetCurator,
}: Props) {
  const currentOrganizationMissing = organizationId &&
    !organizations.some((organization) => organization.ID_ORGANIZATION === organizationId);

  return (
    <CardSection title="Identity" description="Basic information describing this profile.">
      <div className="space-y-6">
        <label className="block space-y-2 text-sm font-medium">
          <span>Email</span>
          <input
            type="email"
            value={email}
            disabled={emailDisabled}
            onChange={(event) => setEmail(event.target.value)}
            className={`${fieldClass} disabled:bg-gray-100 disabled:text-gray-500`}
          />
        </label>

        <div className="grid gap-6 sm:grid-cols-2">
          <div className="space-y-2">
            <label className="block space-y-2 text-sm font-medium">
              <span>Display Name</span>
              <input
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
                placeholder="Retail Media Expert"
                className={fieldClass}
              />
            </label>
            <p className="text-xs text-gray-500">Public name displayed in the application.</p>
          </div>
          <div className="space-y-2">
            <label className="block space-y-2 text-sm font-medium">
              <span>Internal Name</span>
              <input
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="Retail Media Editorial Expert"
                className={fieldClass}
              />
            </label>
            <p className="text-xs text-gray-500">Internal administration name.</p>
          </div>
        </div>

        <div className="space-y-2">
          <label className="block space-y-2 text-sm font-medium">
            <span>Organization</span>
            <select
              value={organizationId}
              onChange={(event) => setOrganizationId(event.target.value)}
              disabled={organizationStatus !== "ready"}
              className={fieldClass}
            >
              <option value="">
                {defaultsToGetCurator ? "GetCurator (default)" : "No organization"}
              </option>
              {currentOrganizationMissing && (
                <option value={organizationId}>Current organization ({organizationId})</option>
              )}
              {organizations.map((organization) => (
                <option key={organization.ID_ORGANIZATION} value={organization.ID_ORGANIZATION}>
                  {organization.NAME}
                </option>
              ))}
            </select>
          </label>
          {organizationStatus === "loading" && <p className="text-sm text-gray-500">Loading organizations…</p>}
          {organizationStatus === "error" && (
            <p role="alert" className="text-sm text-red-600">Unable to load organizations.</p>
          )}
          {company && <p className="text-xs text-gray-500">Previous company label: {company}</p>}
        </div>

        <div className="space-y-2">
          <label className="block space-y-2 text-sm font-medium">
            <span>Description</span>
            <textarea
              rows={4}
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="Short description of this profile..."
              className={`${fieldClass} resize-none`}
            />
          </label>
          <p className="text-xs text-gray-500">
            Used to describe the profile in the admin interface and in the future Expert catalog.
          </p>
        </div>
      </div>
    </CardSection>
  );
}
