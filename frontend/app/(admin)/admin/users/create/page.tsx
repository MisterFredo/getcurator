"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import ProfileEditor from "@/components/admin/users/ProfileEditor";

function CreateProfileEditor() {
  const searchParams = useSearchParams();
  const profileType =
    searchParams.get("profile_type") === "EXPERT" ? "EXPERT" : "USER";

  return <ProfileEditor key={profileType} mode="create" initialProfileType={profileType} />;
}

export default function CreateProfilePage() {
  return (
    <div className="max-w-6xl mx-auto space-y-6">
      <h1 className="text-2xl font-semibold">Create Profile</h1>
      <Suspense fallback={<p>Loading...</p>}>
        <CreateProfileEditor />
      </Suspense>
    </div>
  );
}
