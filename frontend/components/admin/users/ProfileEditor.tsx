"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { api } from "@/lib/api";
import FormActions from "@/components/ui/FormActions";

import ProfileIdentityCard, { type OrganizationOption } from "./ProfileIdentityCard";
import ProfileAccountCard from "./ProfileAccountCard";
import ProfileSecurityCard from "./ProfileSecurityCard";
import ProfileExpertsCard from "./ProfileExpertsCard";
import ProfileUniversesEditor from "./ProfileUniversesEditor";
import ProfilePreferencesEditor from "./ProfilePreferencesEditor";
import ProfileKeywordsEditor from "./ProfileKeywordsEditor";
import ProfileGeographyEditor from "./ProfileGeographyEditor";
import ProfileAIEditor from "./ProfileAIEditor";

type ProfileType = "USER" | "EXPERT";

type Props = {
  mode: "create" | "edit";
  userId?: string;
  initialProfileType?: ProfileType;
};

export default function ProfileEditor({
  mode,
  userId,
  initialProfileType = "USER",
}: Props) {
  const router = useRouter();
  const [loading, setLoading] = useState(mode === "edit");
  const [loadError, setLoadError] = useState(false);
  const [saving, setSaving] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [name, setName] = useState("");
  const [company, setCompany] = useState<string | null>(null);
  const [description, setDescription] = useState("");
  const [profileType, setProfileType] = useState<ProfileType>(initialProfileType);
  const [role, setRole] = useState("user");
  const [language, setLanguage] = useState("fr");
  const [isActive, setIsActive] = useState(true);
  const [expertsRefreshKey, setExpertsRefreshKey] = useState(0);

  const [organizations, setOrganizations] = useState<OrganizationOption[]>([]);
  const [organizationStatus, setOrganizationStatus] =
    useState<"loading" | "ready" | "error">("loading");
  const [originalOrganizationId, setOriginalOrganizationId] = useState("");
  const [organizationId, setOrganizationId] = useState("");

  useEffect(() => {
    let cancelled = false;

    async function loadOrganizations() {
      try {
        const response = await api.get("/user/organizations");
        if (cancelled) return;
        setOrganizations(response.organizations);
        setOrganizationStatus("ready");
      } catch (error) {
        console.error(error);
        if (!cancelled) setOrganizationStatus("error");
      }
    }

    void loadOrganizations();
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (mode !== "edit") return;
    let cancelled = false;

    async function load() {
      try {
        setLoading(true);
        setLoadError(false);
        if (!userId) throw new Error("Missing user ID");
        const response = await api.get(`/user/${userId}`);
        if (cancelled) return;
        const user = response.user;

        setEmail(user.EMAIL ?? "");
        setPassword("");
        setDisplayName(user.DISPLAY_NAME ?? "");
        setName(user.NAME ?? "");
        setCompany(user.COMPANY ?? null);
        setDescription(user.DESCRIPTION ?? "");
        setProfileType(user.PROFILE_TYPE ?? "USER");
        setRole(user.ROLE ?? "user");
        setLanguage(user.LANGUAGE ?? "fr");
        setIsActive(user.IS_ACTIVE ?? true);
        setOriginalOrganizationId(user.ID_ORGANIZATION ?? "");
        setOrganizationId(user.ID_ORGANIZATION ?? "");
      } catch (error) {
        console.error(error);
        if (!cancelled) setLoadError(true);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    void load();
    return () => { cancelled = true; };
  }, [mode, userId]);

  async function save() {
    try {
      setSaving(true);
      const payload = {
        email,
        ...(mode === "create" || password ? { password } : {}),
        name,
        company,
        language,
        role,
        profile_type: profileType,
        display_name: displayName,
        description,
        is_active: isActive,
        ...(organizationId !== originalOrganizationId
          ? { organization_id: organizationId || null }
          : {}),
      };

      if (mode === "create") {
        await api.post("/user/create", payload);
      } else {
        await api.post("/user/update", { user_id: userId, ...payload });
      }

      router.push("/admin/users");
    } catch (error) {
      console.error(error);
      alert("Unable to save profile.");
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <div className="p-8">Loading...</div>;
  if (loadError) return <div role="alert" className="p-8">Unable to load profile.</div>;

  return (
    <div className="space-y-6">
      <ProfileIdentityCard
        email={email}
        setEmail={setEmail}
        displayName={displayName}
        setDisplayName={setDisplayName}
        name={name}
        setName={setName}
        company={company}
        description={description}
        setDescription={setDescription}
        emailDisabled={mode === "edit"}
        organizationId={organizationId}
        setOrganizationId={setOrganizationId}
        organizations={organizations}
        organizationStatus={organizationStatus}
        defaultsToGetCurator={mode === "create" && profileType === "EXPERT"}
      />

      <ProfileAccountCard
        profileType={profileType}
        setProfileType={setProfileType}
        role={role}
        setRole={setRole}
        language={language}
        setLanguage={setLanguage}
        isActive={isActive}
        setIsActive={setIsActive}
      />

      <ProfileSecurityCard password={password} setPassword={setPassword} />

      <FormActions
        saving={saving}
        saveLabel={mode === "create" ? "Create Profile" : "Save Changes"}
        onSave={save}
        onCancel={() => router.push("/admin/users")}
      />

      {mode === "edit" && userId && (
        <>
          <ProfileUniversesEditor
            userId={userId}
            onSaved={() => setExpertsRefreshKey((current) => current + 1)}
          />
          {profileType === "USER" && (
            <ProfileExpertsCard userId={userId} refreshKey={expertsRefreshKey} />
          )}
          <ProfilePreferencesEditor userId={userId} />
          <ProfileKeywordsEditor userId={userId} />
          <ProfileGeographyEditor userId={userId} />
          <ProfileAIEditor userId={userId} />
        </>
      )}
    </div>
  );
}
