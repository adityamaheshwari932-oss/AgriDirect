import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { AnalyticsDashboardPage } from "./AnalyticsDashboardPage";
import { analyticsApi } from "../api/analytics";
import type {
  BuyerPerformanceResponse,
  FarmerPerformanceResponse,
  MarketSummaryResponse,
  DemandSummaryResponse,
} from "../types/analytics";

vi.mock("../api/analytics", () => ({
  analyticsApi: {
    getMyPerformance: vi.fn(),
    getMarketSummary: vi.fn(),
    getDemandSummary: vi.fn(),
  },
}));

const mockAuthUser: { id: string; role: "farmer" | "buyer"; email: string; verification_status: string } = {
  id: "farmer-1",
  role: "farmer",
  email: "farmer@test.com",
  verification_status: "verified",
};

vi.mock("../store/authStore", () => ({
  useAuth: () => ({
    user: mockAuthUser,
    isAuthenticated: true,
  }),
}));

const mockFarmerPerformance: FarmerPerformanceResponse = {
  user_id: "farmer-1",
  role: "farmer",
  total_listings_created: 10,
  active_listings_count: 4,
  realized_sales_volume_by_unit: { kg: "85000" },
  total_realized_revenue: "750000.00",
  top_commodities: [
    {
      product_name: "Wheat",
      unit: "kg",
      quantity: "85000.000",
      gross_amount: "750000.00",
      order_count: 15,
    },
  ],
  average_rating: 4.8,
  total_reviews_received: 12,
  order_outcomes: {
    total_orders: 19,
    pending_confirmation: 1,
    in_progress: 2,
    completed: 15,
    cancelled: 1,
    currently_disputed: 0,
    completed_order_share: 78.95,
    in_progress_share: 10.53,
    pending_share: 5.26,
    dispute_frequency: 0.0,
    cancelled_order_share: 5.26,
    concluded_orders: 16,
    concluded_completion_rate: 93.75,
    concluded_cancellation_rate: 6.25,
  },
  payment_settlement: {
    total_payments_count: 15,
    total_amount_recorded: "750000.00",
    acknowledged_count: 14,
    acknowledged_amount: "700000.00",
    disputed_count: 0,
    disputed_amount: "0.00",
    pending_acknowledgement_count: 1,
    pending_acknowledgement_amount: "50000.00",
    average_acknowledgement_delay_hours: 4.2,
  },
};

const mockBuyerPerformance: BuyerPerformanceResponse = {
  user_id: "buyer-1",
  role: "buyer",
  total_requirements_posted: 6,
  active_requirements_count: 2,
  realized_purchase_volume_by_unit: { quintal: "1200" },
  total_realized_expenditure: "2400000.00",
  top_commodities: [],
  average_rating: null,
  total_reviews_received: 0,
  order_outcomes: {
    total_orders: 10,
    pending_confirmation: 0,
    in_progress: 2,
    completed: 8,
    cancelled: 0,
    currently_disputed: 1,
    completed_order_share: 80.0,
    in_progress_share: 20.0,
    pending_share: 0.0,
    dispute_frequency: 10.0,
    cancelled_order_share: 0.0,
    concluded_orders: 8,
    concluded_completion_rate: 100.0,
    concluded_cancellation_rate: 0.0,
  },
  payment_settlement: {
    total_payments_count: 8,
    total_amount_recorded: "2400000.00",
    acknowledged_count: 7,
    acknowledged_amount: "2100000.00",
    disputed_count: 1,
    disputed_amount: "300000.00",
    pending_acknowledgement_count: 0,
    pending_acknowledgement_amount: "0.00",
    average_acknowledgement_delay_hours: null,
  },
};

const cleanPrivacy = {
  is_suppressed: false,
  suppression_reason: null,
  distinct_farmers_band: "11+",
  distinct_buyers_band: "11+",
  observations_count_band: "11+",
  quantity_suppressed: false,
  gross_value_suppressed: false,
  vwap_suppressed: false,
  arithmetic_mean_suppressed: false,
  median_suppressed: false,
  min_price_suppressed: false,
  max_price_suppressed: false,
};

const mockMarketSummary: MarketSummaryResponse = {
  provenance: {
    generated_at: "2026-03-30T10:00:00Z",
    query_filters: {},
    geographic_level_applied: "national",
    geographic_fallback_triggered: false,
    category_attribution_source: "database",
    is_historical_snapshot: false,
  },
  listed_supply: {
    unit: "kg",
    total_listings_count: 45,
    total_listings_band: "11+",
    distinct_farmers_count: 18,
    distinct_farmers_band: "11+",
    total_listed_quantity: "125000.000",
    average_asking_price: "68.50",
    min_asking_price: "55.00",
    max_asking_price: "80.00",
    privacy: cleanPrivacy,
  },
  realized_trades: {
    unit: "kg",
    total_trades_count: 32,
    total_trades_band: "11+",
    distinct_farmers_count: 15,
    distinct_farmers_band: "11+",
    distinct_buyers_count: 14,
    distinct_buyers_band: "11+",
    total_quantity_traded: "85000.000",
    total_gross_value: "5567500.00",
    vwap: "65.50",
    arithmetic_mean_price: "64.00",
    median_price: "65.00",
    min_price: "58.00",
    max_price: "72.00",
    privacy: cleanPrivacy,
  },
};

const mockDemandSummary: DemandSummaryResponse = {
  provenance: {
    generated_at: "2026-03-30T10:00:00Z",
    query_filters: {},
    geographic_level_applied: "national",
    geographic_fallback_triggered: false,
    category_attribution_source: "database",
    is_historical_snapshot: false,
  },
  active_demand: {
    unit: "kg",
    total_requirements_count: 18,
    total_requirements_band: "11+",
    distinct_buyers_count: 12,
    distinct_buyers_band: "11+",
    total_demanded_quantity: "95000.000",
    negotiable_requirements_count: 12,
    exact_price_requirements_count: 6,
    average_target_price: "63.00",
    privacy: cleanPrivacy,
  },
  concluded_demand_audit: {
    unit: "kg",
    audited_approved_fulfillment_quantity: "60000.000",
    approved_fulfillments_count: 12,
    closed_residual_unfulfilled_quantity: "5000.000",
    includes_soft_deleted_requirements: true,
    audit_note: "Approved requirement fulfillments are permanently retained.",
  },
};

describe("AnalyticsDashboardPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockAuthUser.role = "farmer";
    mockAuthUser.id = "farmer-1";
  });

  it("renders farmer performance tab using exact backend schema and percentage scaling", async () => {
    vi.mocked(analyticsApi.getMyPerformance).mockResolvedValueOnce(mockFarmerPerformance);

    render(<AnalyticsDashboardPage />);

    expect(screen.getByText("Market & Operational Analytics")).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("Total Orders")).toBeInTheDocument();
      expect(screen.getByText("19")).toBeInTheDocument();
      // Backend sends 93.75 (0-100 scale); must NOT render 9375%
      expect(screen.getByText("94%")).toBeInTheDocument();
      expect(screen.queryByText(/9375%/)).not.toBeInTheDocument();
    });
  });

  it("renders buyer performance metrics with null optional fields and zero denominators", async () => {
    mockAuthUser.role = "buyer";
    mockAuthUser.id = "buyer-1";
    vi.mocked(analyticsApi.getMyPerformance).mockResolvedValueOnce({
      ...mockBuyerPerformance,
      order_outcomes: {
        ...mockBuyerPerformance.order_outcomes,
        concluded_orders: 0,
        concluded_completion_rate: null,
      },
    });

    render(<AnalyticsDashboardPage />);

    await waitFor(() => {
      expect(screen.getByText("Total Procurement Spent")).toBeInTheDocument();
      expect(screen.getByText("Total Procurement Expenditure")).toBeInTheDocument();
      expect(screen.getByText("6")).toBeInTheDocument();
      expect(screen.getAllByText("N/A").length).toBeGreaterThanOrEqual(1);
    });
  });

  it("switches to market summary tab and renders actual backend listed_supply & realized_trades", async () => {
    vi.mocked(analyticsApi.getMyPerformance).mockResolvedValueOnce(mockFarmerPerformance);
    vi.mocked(analyticsApi.getMarketSummary).mockResolvedValueOnce(mockMarketSummary);

    render(<AnalyticsDashboardPage />);

    fireEvent.click(screen.getByText("Market Supply & Price Index"));

    await waitFor(() => {
      expect(analyticsApi.getMarketSummary).toHaveBeenCalled();
      expect(screen.getByText("Active Supply")).toBeInTheDocument();
      expect(screen.getByText("45")).toBeInTheDocument();
      expect(screen.getByText("32")).toBeInTheDocument();
    });
  });

  it("handles suppressed/null counts, zero datasets, and large numbers without crashing", async () => {
    vi.mocked(analyticsApi.getMyPerformance).mockResolvedValueOnce({
      ...mockFarmerPerformance,
      total_realized_revenue: "125000000.00",
    });
    vi.mocked(analyticsApi.getMarketSummary).mockResolvedValueOnce({
      provenance: mockMarketSummary.provenance,
      listed_supply: {
        unit: null,
        total_listings_count: null,
        total_listings_band: "1-2",
        distinct_farmers_count: null,
        distinct_farmers_band: "1-2",
        total_listed_quantity: null,
        privacy: {
          ...cleanPrivacy,
          is_suppressed: true,
          suppression_reason: "INSUFFICIENT_PARTICIPANT_DIVERSITY",
          quantity_suppressed: true,
          vwap_suppressed: true,
        },
      },
      realized_trades: {
        unit: null,
        total_trades_count: 0,
        total_trades_band: "0",
        total_quantity_traded: null,
        vwap: null,
        arithmetic_mean_price: null,
        privacy: {
          ...cleanPrivacy,
          is_suppressed: true,
          suppression_reason: "INSUFFICIENT_PARTICIPANT_DIVERSITY",
          vwap_suppressed: true,
        },
      },
    });

    render(<AnalyticsDashboardPage />);
    fireEvent.click(screen.getByText("Market Supply & Price Index"));

    await waitFor(() => {
      expect(screen.getByText("INSUFFICIENT_PARTICIPANT_DIVERSITY")).toBeInTheDocument();
      expect(screen.getByText("1-2")).toBeInTheDocument();
      expect(screen.getByText("0")).toBeInTheDocument();
      expect(screen.getByText("[Suppressed for Confidentiality]")).toBeInTheDocument();
    });
  });

  it("switches to demand trends tab and renders active_demand & concluded_demand_audit", async () => {
    vi.mocked(analyticsApi.getMyPerformance).mockResolvedValueOnce(mockFarmerPerformance);
    vi.mocked(analyticsApi.getDemandSummary).mockResolvedValueOnce(mockDemandSummary);

    render(<AnalyticsDashboardPage />);

    fireEvent.click(screen.getByText("Commercial Demand Trends"));

    await waitFor(() => {
      expect(analyticsApi.getDemandSummary).toHaveBeenCalled();
      expect(screen.getByText("Commercial Demand Summary")).toBeInTheDocument();
      expect(screen.getByText("18")).toBeInTheDocument();
      expect(screen.getByText("12")).toBeInTheDocument();
    });
  });

  it("renders API error state with retry button on failed fetch", async () => {
    vi.mocked(analyticsApi.getMyPerformance).mockRejectedValueOnce(new Error("Backend unreachable"));

    render(<AnalyticsDashboardPage />);

    await waitFor(() => {
      expect(screen.getByText("Backend unreachable")).toBeInTheDocument();
      expect(screen.getByText("Retry")).toBeInTheDocument();
    });
  });
});

