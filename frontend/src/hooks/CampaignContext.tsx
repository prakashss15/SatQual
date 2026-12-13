import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "../services/api";
import type { Campaign } from "../types";

// The campaign chosen in the top bar is shared by every page through this context.
interface Ctx {
  campaigns: Campaign[];
  selectedId: number | null;
  select: (id: number | null) => void;
  refresh: () => Promise<void>;
}
const CampaignContext = createContext<Ctx>({ campaigns: [], selectedId: null, select: () => {}, refresh: async () => {} });

export function CampaignProvider({ children }: { children: ReactNode }) {
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);

  async function refresh() {
    try {
      const list = await api.get<Campaign[]>("/campaigns?kind=qualification");
      setCampaigns(list);
      // default: newest completed campaign
      setSelectedId((cur) => cur ?? list.find((c) => c.status === "COMPLETED")?.id ?? null);
    } catch {
      setCampaigns([]);
    }
  }
  useEffect(() => {
    refresh();
  }, []);

  return <CampaignContext.Provider value={{ campaigns, selectedId, select: setSelectedId, refresh }}>{children}</CampaignContext.Provider>;
}

export const useCampaign = () => useContext(CampaignContext);
