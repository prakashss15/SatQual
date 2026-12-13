import { BrowserRouter, Route, Routes } from "react-router-dom";
import MainLayout from "./layouts/MainLayout";
import { CampaignProvider } from "./hooks/CampaignContext";
import Overview from "./pages/Overview";
import SatelliteDesign from "./pages/SatelliteDesign";
import TelemetrySimulator from "./pages/TelemetrySimulator";
import HealthMonitoring from "./pages/HealthMonitoring";
import AnomalyAnalysis from "./pages/AnomalyAnalysis";
import StructuralCalculations from "./pages/StructuralCalculations";
import ModalAnalysis from "./pages/ModalAnalysis";
import VibrationAnalysis from "./pages/VibrationAnalysis";
import QualificationCampaign from "./pages/QualificationCampaign";
import DatabaseExplorer from "./pages/DatabaseExplorer";
import Reports from "./pages/Reports";
import Methodology from "./pages/Methodology";

export default function App() {
  return (
    <CampaignProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<MainLayout />}>
            <Route path="/" element={<Overview />} />
            <Route path="/design" element={<SatelliteDesign />} />
            <Route path="/telemetry" element={<TelemetrySimulator />} />
            <Route path="/health" element={<HealthMonitoring />} />
            <Route path="/anomalies" element={<AnomalyAnalysis />} />
            <Route path="/structural" element={<StructuralCalculations />} />
            <Route path="/modal" element={<ModalAnalysis />} />
            <Route path="/vibration" element={<VibrationAnalysis />} />
            <Route path="/campaign" element={<QualificationCampaign />} />
            <Route path="/database" element={<DatabaseExplorer />} />
            <Route path="/reports" element={<Reports />} />
            <Route path="/methodology" element={<Methodology />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </CampaignProvider>
  );
}
