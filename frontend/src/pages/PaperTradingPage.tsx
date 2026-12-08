import { Construction } from "lucide-react";
import { PageHeader, Panel } from "../components/Primitives";
import { EmptyState } from "../components/States";

export function PaperTradingPage() {
  return (
    <>
      <PageHeader
        eyebrow="PAPER TRADING"
        title="Simulation account"
        description="Paper trading will be available when the backend exposes account, order, and position APIs."
      />
      <Panel className="paper-trading-panel">
        <EmptyState
          title="Paper trading is not connected"
          description="The current API has no paper-trading endpoints. No simulated cash, positions, orders, or P&L are shown."
          action={<span className="feature-pending"><Construction size={14} /> Backend support required</span>}
        />
      </Panel>
    </>
  );
}
