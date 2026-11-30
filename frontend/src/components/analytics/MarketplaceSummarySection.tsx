import React from "react";
import {
  TrendingUp,
  Package,
  Layers,
  BarChart3,
  MapPin,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { PrivacySuppressionBadge } from "./PrivacySuppressionBadge";
import type { MarketSummaryResponse, DemandSummaryResponse } from "../../types/analytics";
import { formatCurrency, formatNumber } from "../../utils/formatters";

interface MarketplaceSummarySectionProps {
  marketSummary?: MarketSummaryResponse | null;
  demandSummary?: DemandSummaryResponse | null;
  isLoading?: boolean;
}

export const MarketplaceSummarySection: React.FC<MarketplaceSummarySectionProps> = ({
  marketSummary,
  demandSummary,
  isLoading = false,
}) => {
  const { t } = useTranslation(["analytics", "common"]);

  if (isLoading) {
    return (
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 animate-pulse">
        {[1, 2, 3].map((i) => (
          <div key={i} className="h-44 bg-card rounded-xl border border-border p-5 space-y-3">
            <div className="h-4 bg-secondary rounded w-1/3" />
            <div className="h-8 bg-secondary rounded w-2/3" />
            <div className="h-4 bg-secondary rounded w-1/2" />
          </div>
        ))}
      </div>
    );
  }

  if (!marketSummary && !demandSummary) {
    return (
      <div className="p-8 text-center text-xs text-muted-foreground bg-card rounded-xl border border-border">
        {t("analytics:no_aggregate_data", "No aggregate market data available for the selected filters.")}
      </div>
    );
  }

  const listedSupply = marketSummary?.listed_supply;
  const realizedTrades = marketSummary?.realized_trades;
  const activeDemand = demandSummary?.active_demand;
  const concludedAudit = demandSummary?.concluded_demand_audit;

  const activePrivacy = marketSummary
    ? realizedTrades?.privacy.is_suppressed
      ? realizedTrades.privacy
      : listedSupply?.privacy ?? realizedTrades?.privacy
    : activeDemand?.privacy;

  const activeProvenance = marketSummary?.provenance ?? demandSummary?.provenance;

  const renderCountOrBand = (count?: number | null, band?: string | null) => {
    if (count !== null && count !== undefined) {
      return formatNumber(count);
    }
    return band ?? t("analytics:suppressed", "Suppressed");
  };

  return (
    <div className="space-y-6">
      {/* Privacy and Provenance Header Banner */}
      {(activePrivacy || activeProvenance) && (
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 p-3.5 rounded-xl bg-secondary/30 border border-border text-xs">
          {activePrivacy && <PrivacySuppressionBadge privacy={activePrivacy} />}
          {activeProvenance && (
            <div className="text-[11px] text-muted-foreground flex items-center gap-1.5">
              <MapPin className="w-3.5 h-3.5" />
              <span>
                {t("analytics:geo_scope", "Geographic scope:")}{" "}
                <span className="font-semibold capitalize text-foreground">
                  {activeProvenance.geographic_level_applied}
                </span>
              </span>
            </div>
          )}
        </div>
      )}

      {/* Realized Market Metrics Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
        {/* Listed Supply */}
        {listedSupply && (
          <div className="bg-card p-5 rounded-xl border border-border shadow-xs space-y-3">
            <div className="flex items-center justify-between text-muted-foreground text-xs font-semibold uppercase tracking-wider">
              <span>{t("analytics:active_supply", "Active Supply")}</span>
              <Package className="w-4 h-4 text-emerald-600" />
            </div>
            <div>
              <div className="text-3xl font-extrabold text-foreground">
                {renderCountOrBand(listedSupply.total_listings_count, listedSupply.total_listings_band)}
              </div>
              <p className="text-xs text-muted-foreground mt-0.5">
                {t("analytics:active_listings", "Active produce listings")}
              </p>
            </div>
            {listedSupply.total_listed_quantity !== null &&
              listedSupply.total_listed_quantity !== undefined && (
                <div className="text-xs text-foreground pt-2 border-t border-border/50">
                  <span className="text-muted-foreground">
                    {t("analytics:available_volume", "Available volume:")}{" "}
                  </span>
                  <span className="font-semibold">
                    {formatNumber(listedSupply.total_listed_quantity)}{" "}
                    {listedSupply.unit || "kg"}
                  </span>
                </div>
              )}
          </div>
        )}

        {/* Realized Trades & Volume */}
        {realizedTrades && (
          <div className="bg-card p-5 rounded-xl border border-border shadow-xs space-y-3">
            <div className="flex items-center justify-between text-muted-foreground text-xs font-semibold uppercase tracking-wider">
              <span>{t("analytics:settled_trades", "Settled Trades")}</span>
              <BarChart3 className="w-4 h-4 text-primary" />
            </div>
            <div>
              <div className="text-3xl font-extrabold text-foreground">
                {renderCountOrBand(realizedTrades.total_trades_count, realizedTrades.total_trades_band)}
              </div>
              <p className="text-xs text-muted-foreground mt-0.5">
                {t("analytics:concluded_orders", "Concluded orders")}
              </p>
            </div>
            {realizedTrades.total_quantity_traded !== null &&
              realizedTrades.total_quantity_traded !== undefined && (
                <div className="text-xs text-foreground pt-2 border-t border-border/50">
                  <span className="text-muted-foreground">
                    {t("analytics:volume_traded", "Volume traded:")}{" "}
                  </span>
                  <span className="font-semibold">
                    {formatNumber(realizedTrades.total_quantity_traded)}{" "}
                    {realizedTrades.unit || "kg"}
                  </span>
                </div>
              )}
          </div>
        )}

        {/* Realized Price Indices / VWAP */}
        {realizedTrades && (
          <div className="bg-card p-5 rounded-xl border border-border shadow-xs space-y-3">
            <div className="flex items-center justify-between text-muted-foreground text-xs font-semibold uppercase tracking-wider">
              <span>{t("analytics:vwap_benchmark", "VWAP Benchmark")}</span>
              <TrendingUp className="w-4 h-4 text-blue-600" />
            </div>
            <div>
              {realizedTrades.privacy.vwap_suppressed ||
              realizedTrades.vwap === null ||
              realizedTrades.vwap === undefined ? (
                <div className="text-base font-bold text-amber-600 py-1">
                  {t("analytics:suppressed_confidentiality", "[Suppressed for Confidentiality]")}
                </div>
              ) : (
                <div className="text-3xl font-extrabold text-foreground">
                  {formatCurrency(realizedTrades.vwap, {
                    minimumFractionDigits: 2,
                    maximumFractionDigits: 2,
                  })}
                  <span className="text-xs font-normal text-muted-foreground">
                    /{realizedTrades.unit || "kg"}
                  </span>
                </div>
              )}
              <p className="text-xs text-muted-foreground mt-0.5">
                {t("analytics:vwap_desc", "Volume-weighted average realized price")}
              </p>
            </div>
            {realizedTrades.arithmetic_mean_price !== null &&
              realizedTrades.arithmetic_mean_price !== undefined &&
              !realizedTrades.privacy.arithmetic_mean_suppressed && (
                <div className="text-xs text-foreground pt-2 border-t border-border/50 flex justify-between">
                  <span className="text-muted-foreground">
                    {t("analytics:mean_price", "Mean Price:")}{" "}
                  </span>
                  <span className="font-semibold">
                    {formatCurrency(realizedTrades.arithmetic_mean_price, {
                      minimumFractionDigits: 2,
                      maximumFractionDigits: 2,
                    })}
                  </span>
                </div>
              )}
          </div>
        )}

        {/* Active Demand & Concluded Fulfillment Audit */}
        {activeDemand && concludedAudit && (
          <div className="bg-card p-5 rounded-xl border border-border shadow-xs space-y-3 md:col-span-3">
            <div className="flex items-center justify-between text-muted-foreground text-xs font-semibold uppercase tracking-wider">
              <span>{t("analytics:demand_summary", "Commercial Demand Summary")}</span>
              <Layers className="w-4 h-4 text-purple-600" />
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-1">
              <div>
                <span className="text-xs text-muted-foreground block">
                  {t("analytics:active_requirements", "Active Requirements")}
                </span>
                <span className="text-2xl font-bold text-foreground">
                  {renderCountOrBand(
                    activeDemand.total_requirements_count,
                    activeDemand.total_requirements_band
                  )}
                </span>
              </div>
              <div>
                <span className="text-xs text-muted-foreground block">
                  {t("analytics:demanded_volume", "Demanded Volume")}
                </span>
                <span className="text-2xl font-bold text-foreground">
                  {activeDemand.total_demanded_quantity !== null &&
                  activeDemand.total_demanded_quantity !== undefined
                    ? `${formatNumber(activeDemand.total_demanded_quantity)} ${
                        activeDemand.unit || "kg"
                      }`
                    : t("common:not_available", "N/A")}
                </span>
              </div>
              <div>
                <span className="text-xs text-muted-foreground block">
                  {t("analytics:approved_fulfillments", "Approved Fulfillments")}
                </span>
                <span className="text-2xl font-bold text-emerald-600">
                  {concludedAudit.approved_fulfillments_count !== null &&
                  concludedAudit.approved_fulfillments_count !== undefined
                    ? formatNumber(concludedAudit.approved_fulfillments_count)
                    : t("analytics:suppressed", "Suppressed")}
                </span>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

