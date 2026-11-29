"use client";

import {
  useEffect,
  useState,
} from "react";

import Link from "next/link";

import {
  api,
} from "@/lib/api";


/* =========================================================
   TYPES
========================================================= */

type ProfileType = "USER" | "EXPERT";

type User = {

  ID_USER: string;

  EMAIL: string;

  NAME?: string;

  DISPLAY_NAME?: string;

  COMPANY?: string;

  LANGUAGE?: string;

  ROLE?: string;

  PROFILE_TYPE?:
    | "USER"
    | "EXPERT";

  IS_ACTIVE?: boolean;

  CREATED_AT?: string;

  HAS_FAVORITES?: boolean;

  KEYWORDS_COUNT?: number;

  GEOGRAPHY_1?: string;

  HAS_PROFILE?: boolean;

  LAST_ACCESS_AT?: string | null;

  SESSIONS_7D?: number;

  SESSIONS_30D?: number;

  ACTIVE_DAYS_30D?: number;

};

/* =========================================================
   FORMAT ACCESS DATE
========================================================= */

function formatAccessDate(
  value?: string | null,
) {

  if (!value) {
    return null;
  }

  const date =
    new Date(value);

  if (
    Number.isNaN(
      date.getTime()
    )
  ) {
    return null;
  }

  return new Intl.DateTimeFormat(
    "en-GB",
    {
      dateStyle: "medium",
      timeStyle: "short",
    },
  ).format(
    date,
  );
}


/* =========================================================
   PAGE
========================================================= */

const collator = new Intl.Collator("fr", { sensitivity: "base", numeric: true });

function companyLabel(user: User) {
  return user.PROFILE_TYPE === "EXPERT" ? "GetCurator" : user.COMPANY?.trim() ?? "";
}

function userLabel(user: User) {
  return user.DISPLAY_NAME || user.NAME || user.EMAIL;
}

export default function UsersPage() {

  const [
    users,
    setUsers,
  ] = useState<User[]>([]);

  const [
    loading,
    setLoading,
  ] = useState(true);

  const [profileType, setProfileType] = useState<ProfileType | "ALL">("ALL");
  const [status, setStatus] = useState<"ALL" | "ACTIVE" | "INACTIVE">("ALL");
  const [loadError, setLoadError] = useState(false);

  const [
    deletingId,
    setDeletingId,
  ] = useState<string | null>(
    null,
  );


  /* =====================================================
     LOAD USERS
  ===================================================== */

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const types: ProfileType[] = ["USER", "EXPERT"];
        const groups = await Promise.all(
          types.map(async (type) => {
            const response = await api.get(`/user/list?profile_type=${type}`);
            const items: User[] = response?.users ?? [];
            return items.map((user) => ({
              ...user,
              PROFILE_TYPE: user.PROFILE_TYPE ?? type,
            }));
          }),
        );

        if (!cancelled) {
          const byId = new Map(groups.flat().map((user) => [user.ID_USER, user]));
          setUsers(Array.from(byId.values()));
        }
      } catch (error) {
        console.error("Error loading users", error);
        if (!cancelled) setLoadError(true);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    void load();
    return () => {
      cancelled = true;
    };
  }, []);

  /* =====================================================
     DELETE USER
  ===================================================== */

  async function handleDelete(
    user: User,
  ) {

    const label = userLabel(user);

    const confirmed =
      window.confirm(
        `Delete "${label}" ?`,
      );

    if (!confirmed) {

      return;

    }

    try {

      setDeletingId(
        user.ID_USER,
      );

      await api.delete(
        `/user/${user.ID_USER}`,
      );

      setUsers(
        (previousUsers) =>
          previousUsers.filter(
            (item) =>
              item.ID_USER
              !== user.ID_USER,
          ),
      );

    } catch (error) {

      console.error(
        "❌ error deleting user",
        error,
      );

      alert(
        "Unable to delete user",
      );

    } finally {

      setDeletingId(
        null,
      );

    }

  }


  const visibleUsers = users
    .filter((user) =>
      (profileType === "ALL" || user.PROFILE_TYPE === profileType) &&
      (status === "ALL" || Boolean(user.IS_ACTIVE) === (status === "ACTIVE")),
    )
    .sort((left, right) => {
      const leftCompany = companyLabel(left);
      const rightCompany = companyLabel(right);
      return (
        Number(!leftCompany) - Number(!rightCompany) ||
        collator.compare(leftCompany, rightCompany) ||
        collator.compare(userLabel(left), userLabel(right)) ||
        collator.compare(left.EMAIL, right.EMAIL)
      );
    });

  /* =====================================================
     RENDER
  ===================================================== */

  return (

    <div className="space-y-6">

      {/* ================================================= */}
      {/* HEADER */}
      {/* ================================================= */}

      <div className="flex items-center justify-between">

        <div className="space-y-3">

          <h1 className="text-xl font-semibold">

            Users

          </h1>

          <div className="flex flex-wrap gap-3">
            <label className="flex items-center gap-2 text-sm">
              Profile type
              <select
                className="rounded-lg border px-3 py-2"
                value={profileType}
                onChange={(event) => setProfileType(event.target.value as typeof profileType)}
              >
                <option value="ALL">All profiles</option>
                <option value="USER">Users</option>
                <option value="EXPERT">Experts</option>
              </select>
            </label>
            <label className="flex items-center gap-2 text-sm">
              Status
              <select
                className="rounded-lg border px-3 py-2"
                value={status}
                onChange={(event) => setStatus(event.target.value as typeof status)}
              >
                <option value="ALL">All statuses</option>
                <option value="ACTIVE">Active</option>
                <option value="INACTIVE">Inactive</option>
              </select>
            </label>
          </div>
        </div>

        <div className="flex flex-wrap gap-2">
          <Link
            href="/admin/users/create?profile_type=USER"
            className="rounded-lg bg-ratecard-blue px-4 py-2 text-sm text-white"
          >
            + Create user
          </Link>
          <Link
            href="/admin/users/create?profile_type=EXPERT"
            className="rounded-lg border px-4 py-2 text-sm"
          >
            + Create expert
          </Link>
        </div>
      </div>

      {/* ================================================= */}
      {/* TABLE */}
      {/* ================================================= */}

      <div className="overflow-x-auto rounded-xl border bg-white">
        {loading ? (

          <div className="p-6 text-sm text-gray-500">

            Loading...

          </div>

        ) : loadError ? (
          <div role="alert" className="p-6 text-sm text-red-600">
            Unable to load users and experts.
          </div>
        ) : visibleUsers.length === 0 ? (

          <div className="p-6 text-sm text-gray-500">

            No matching profiles

          </div>

        ) : (

          <table className="w-full text-sm">

            <thead className="border-b bg-gray-50">

              <tr>

                <th className="p-3 text-left">
                  Email
                </th>

                <th className="p-3 text-left">
                  Name
                </th>

                <th aria-sort="ascending" className="p-3 text-left">
                  Company
                </th>

                <th className="p-3 text-left">
                  Profile type
                </th>

                <th className="p-3 text-left">
                  Language
                </th>

                <th className="p-3 text-left">
                  Role
                </th>

                <th className="p-3 text-left">
                  Status
                </th>

                <th className="p-3 text-left">
                  Favorites
                </th>

                <th className="p-3 text-left">
                  Keywords
                </th>

                <th className="p-3 text-left">
                  Geo
                </th>

                <th className="p-3 text-left">
                  Profile
                </th>

                <th className="p-3 text-left">
                  Access
                </th>

                <th className="p-3 text-left">
                  Actions
                </th>

              </tr>

            </thead>

            <tbody>

              {visibleUsers.map(
                (user) => (

                  <tr
                    key={user.ID_USER}
                    className="border-b hover:bg-gray-50"
                  >

                    {/* ===================================== */}
                    {/* EMAIL */}
                    {/* ===================================== */}

                    <td className="p-3">

                      {user.EMAIL}

                    </td>

                    {/* ===================================== */}
                    {/* NAME */}
                    {/* ===================================== */}

                    <td className="p-3">

                      {user.DISPLAY_NAME
                        || user.NAME
                        || "-"}

                    </td>

                    {/* ===================================== */}
                    {/* COMPANY */}
                    {/* ===================================== */}

                    <td className="p-3">

                      {companyLabel(user) || "-"}

                    </td>

                    <td className="p-3">
                      {user.PROFILE_TYPE === "EXPERT" ? "Expert" : "User"}

                    </td>

                    {/* ===================================== */}
                    {/* LANGUAGE */}
                    {/* ===================================== */}

                    <td className="p-3">

                      {user.LANGUAGE || "fr"}

                    </td>

                    {/* ===================================== */}
                    {/* ROLE */}
                    {/* ===================================== */}

                    <td className="p-3">

                      {user.ROLE === "admin" ? (

                        <span className="font-medium text-blue-600">

                          Admin

                        </span>

                      ) : (

                        <span className="text-gray-600">

                          User

                        </span>

                      )}

                    </td>

                    {/* ===================================== */}
                    {/* STATUS */}
                    {/* ===================================== */}

                    <td className="p-3">

                      {user.IS_ACTIVE ? (

                        <span className="font-medium text-green-600">

                          Active

                        </span>

                      ) : (

                        <span className="text-gray-400">

                          Inactive

                        </span>

                      )}

                    </td>

                    {/* ===================================== */}
                    {/* FAVORITES */}
                    {/* ===================================== */}

                    <td className="p-3">

                      {user.HAS_FAVORITES ? (

                        <span className="font-medium text-green-600">

                          Yes

                        </span>

                      ) : (

                        <span className="text-gray-400">

                          No

                        </span>

                      )}

                    </td>

                    {/* ===================================== */}
                    {/* KEYWORDS */}
                    {/* ===================================== */}

                    <td className="p-3">

                      {user.KEYWORDS_COUNT ? (

                        <span className="font-medium">

                          {user.KEYWORDS_COUNT}

                        </span>

                      ) : (

                        <span className="text-gray-400">

                          0

                        </span>

                      )}

                    </td>

                    {/* ===================================== */}
                    {/* GEO */}
                    {/* ===================================== */}

                    <td className="p-3">

                      {user.GEOGRAPHY_1 ? (

                        <span>

                          {user.GEOGRAPHY_1}

                        </span>

                      ) : (

                        <span className="text-gray-400">

                          -

                        </span>

                      )}

                    </td>

                    {/* ===================================== */}
                    {/* PROFILE */}
                    {/* ===================================== */}

                    <td className="p-3">

                      {user.HAS_PROFILE ? (

                        <span className="font-medium text-green-600">

                          ✓

                        </span>

                      ) : (

                        <span className="text-gray-400">

                          -

                        </span>

                      )}

                    </td>

                    {/* ===================================== */}
                    {/* ACCESS */}
                    {/* ===================================== */}
                    
                    <td className="p-3">
                    
                      {user.LAST_ACCESS_AT ? (
                    
                        <div className="min-w-[190px]">
                    
                          <div className="font-medium text-gray-900">
                    
                            {formatAccessDate(
                              user.LAST_ACCESS_AT,
                            )}
                    
                          </div>
                    
                          <div className="mt-1 text-xs text-gray-500">
                    
                            7d: {user.SESSIONS_7D ?? 0}
                    
                            <span className="mx-1">
                              ·
                            </span>
                    
                            30d: {user.SESSIONS_30D ?? 0}
                            {" "}
                            sessions
                    
                            <span className="mx-1">
                              /
                            </span>
                    
                            {user.ACTIVE_DAYS_30D ?? 0}
                            {" "}
                            active days
                    
                          </div>
                    
                        </div>
                    
                      ) : (
                    
                        <span className="text-gray-400">
                    
                          Never
                    
                        </span>
                    
                      )}
                    
                    </td>

                    {/* ===================================== */}
                    {/* ACTIONS */}
                    {/* ===================================== */}

                    <td className="p-3">

                      <div className="flex items-center gap-3">

                        <Link
                          href={`/admin/users/${user.ID_USER}`}
                          className="text-ratecard-blue hover:underline"
                        >
                          Edit
                        </Link>

                        <button
                          type="button"
                          onClick={() =>
                            handleDelete(
                              user,
                            )
                          }
                          disabled={
                            deletingId
                            === user.ID_USER
                          }
                          className="text-red-600 hover:underline disabled:opacity-40"
                        >
                          {deletingId
                            === user.ID_USER
                            ? "Deleting..."
                            : "Delete"}
                        </button>

                      </div>

                    </td>

                  </tr>

                ),
              )}

            </tbody>

          </table>

        )}

      </div>

    </div>

  );

}
