/**
 * Domain types for AgriDirect Descriptive Market Analytics (Module 9).
 * Aligned with backend Pydantic models in app.analytics.schemas.
 */

export interface ProvenanceMeta {
  generated_at: string;
  query_filters: Record<string, unknown>;
  geographic_level_applied: "city" | "state" | "national";
  geographic_fallback_triggered: boolean;
  category_attribution_source: string;
  is_historical_snapshot: boolean;
}

export interface PrivacyMeta {
  is_suppressed: boolean;
  suppression_reason?: string | null;
  distinct_farmers_band?: string | null;
  distinct_buyers_band?: string | null;
  observations_count_band?: string | null;
  quantity_suppressed: boolean;
  gross_value_suppressed: boolean;
  vwap_suppressed: boolean;
  arithmetic_mean_suppressed: boolean;
  median_suppressed: boolean;
  min_price_suppressed: boolean;
  max_price_suppressed: boolean;
}

export interface ListedSupplySummary {
  unit?: string | null;
  total_listings_count?: number | null;
  total_listings_band?: string | null;
  distinct_farmers_count?: number | null;
  distinct_farmers_band?: string | null;
  total_listed_quantity?: string | number | null;
  average_asking_price?: string | number | null;
  min_asking_price?: string | number | null;
  max_asking_price?: string | number | null;
  privacy: PrivacyMeta;
}

export interface RealizedTradesSummary {
  unit?: string | null;
  total_trades_count?: number | null;
  total_trades_band?: string | null;
  distinct_farmers_count?: number | null;
  distinct_farmers_band?: string | null;
  distinct_buyers_count?: number | null;
  distinct_buyers_band?: string | null;
  total_quantity_traded?: string | number | null;
  total_gross_value?: string | number | null;
  vwap?: string | number | null;
  arithmetic_mean_price?: string | number | null;
  median_price?: string | number | null;
  min_price?: string | number | null;
  max_price?: string | number | null;
  privacy: PrivacyMeta;
}

export interface MarketSummaryResponse {
  provenance: ProvenanceMeta;
  listed_supply: ListedSupplySummary;
  realized_trades: RealizedTradesSummary;
}

export interface ActiveDemandSummary {
  unit?: string | null;
  total_requirements_count?: number | null;
  total_requirements_band?: string | null;
  distinct_buyers_count?: number | null;
  distinct_buyers_band?: string | null;
  total_demanded_quantity?: string | number | null;
  negotiable_requirements_count?: number | null;
  exact_price_requirements_count?: number | null;
  average_target_price?: string | number | null;
  privacy: PrivacyMeta;
}

export interface ConcludedDemandAudit {
  unit?: string | null;
  audited_approved_fulfillment_quantity?: string | number | null;
  approved_fulfillments_count?: number | null;
  closed_residual_unfulfilled_quantity?: string | number | null;
  is_suppressed?: boolean;
  distinct_buyers_band?: string | null;
  includes_soft_deleted_requirements: boolean;
  audit_note: string;
}

export interface DemandSummaryResponse {
  provenance: ProvenanceMeta;
  active_demand: ActiveDemandSummary;
  concluded_demand_audit: ConcludedDemandAudit;
}

export interface OrderOutcomeBreakdown {
  total_orders: number;
  pending_confirmation: number;
  in_progress: number;
  completed: number;
  cancelled: number;
  currently_disputed: number;
  completed_order_share?: number | null;
  in_progress_share?: number | null;
  pending_share?: number | null;
  dispute_frequency?: number | null;
  cancelled_order_share?: number | null;
  concluded_orders: number;
  concluded_completion_rate?: number | null;
  concluded_cancellation_rate?: number | null;
}

export interface PaymentSettlementBreakdown {
  total_payments_count: number;
  total_amount_recorded: string;
  acknowledged_count: number;
  acknowledged_amount: string;
  disputed_count: number;
  disputed_amount: string;
  pending_acknowledgement_count: number;
  pending_acknowledgement_amount: string;
  average_acknowledgement_delay_hours?: number | null;
}

export interface TopCommodityPerformance {
  product_name: string;
  unit: string;
  quantity: string | number;
  gross_amount: string | number;
  order_count: number;
}

export interface FarmerPerformanceResponse {
  user_id: string;
  role: "farmer";
  total_listings_created: number;
  active_listings_count: number;
  order_outcomes: OrderOutcomeBreakdown;
  realized_sales_volume_by_unit: Record<string, string>;
  total_realized_revenue: string;
  top_commodities: TopCommodityPerformance[];
  payment_settlement: PaymentSettlementBreakdown;
  average_rating?: number | null;
  total_reviews_received: number;
}

export interface BuyerPerformanceResponse {
  user_id: string;
  role: "buyer";
  total_requirements_posted: number;
  active_requirements_count: number;
  order_outcomes: OrderOutcomeBreakdown;
  realized_purchase_volume_by_unit: Record<string, string>;
  total_realized_expenditure: string;
  top_commodities: TopCommodityPerformance[];
  payment_settlement: PaymentSettlementBreakdown;
  average_rating?: number | null;
  total_reviews_received: number;
}

export type MyPerformanceResponse = FarmerPerformanceResponse | BuyerPerformanceResponse;

export interface MarketAnalyticsFilterParams {
  product_name?: string;
  category_id?: string;
  state?: string;
  city?: string;
  unit?: string;
  start_date?: string; // YYYY-MM-DD
  end_date?: string; // YYYY-MM-DD
}

