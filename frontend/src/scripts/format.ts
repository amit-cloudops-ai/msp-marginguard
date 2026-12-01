export function formatMoney(value: unknown, currency = "INR"): string {
  if (value === null || value === undefined || value === "") return "—";
  const amount = Number(value);
  if (!Number.isFinite(amount)) return "—";
  try {
    return new Intl.NumberFormat("en-IN", { style: "currency", currency, maximumFractionDigits: 0 }).format(amount);
  } catch {
    return currency + " " + amount.toLocaleString("en-IN");
  }
}

export function completeManifest(flags: Record<string, boolean>) {
  return {
    revenue: flags.revenue === true,
    cloud_cost: flags.cloud_cost === true,
    labour: flags.labour === true,
    other_direct_cost: flags.other_direct_cost === true,
  };
}
