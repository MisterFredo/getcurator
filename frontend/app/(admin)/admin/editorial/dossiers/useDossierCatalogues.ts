"use client";

import {useEffect, useState} from "react";
import {api} from "@/lib/api";

type Universe = {id_universe: string; label: string};
type Referent = {
  ID_USER: string;
  DISPLAY_NAME?: string;
  NAME?: string;
  ORGANIZATION_NAME?: string | null;
  PROFILE_TYPE?: string;
  IS_ACTIVE?: boolean;
};

export function referentLabel(user: Referent) {
  return [user.DISPLAY_NAME || user.NAME || user.ID_USER, user.ORGANIZATION_NAME,
    user.PROFILE_TYPE === "EXPERT" ? "Expert" : "Utilisateur"].filter(Boolean).join(" · ");
}

export function useDossierCatalogues() {
  const [universes, setUniverses] = useState<Universe[]>();
  const [referents, setReferents] = useState<Referent[]>();
  const [universeError, setUniverseError] = useState("");
  const [referentError, setReferentError] = useState("");

  useEffect(() => {
    let active = true;
    void api.get("/universe/list").then(({universes}: {universes: Universe[]}) => {
      if (active) setUniverses([...universes].sort((a, b) => a.label.localeCompare(b.label, "fr")));
    }).catch(() => {if (active) setUniverseError("Le catalogue des univers est indisponible.");});
    void api.get("/user/list").then(({users}: {users: Referent[]}) => {
      if (active) setReferents([...users].sort((a, b) => referentLabel(a).localeCompare(referentLabel(b), "fr")));
    }).catch(() => {if (active) setReferentError("La liste des référents est indisponible.");});
    return () => {active = false;};
  }, []);

  return {universes, referents, universeError, referentError};
}
