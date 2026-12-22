import React from "react";

function Icon({ size = 18, className = "", ...props }) {
  return <span aria-hidden="true" className={`cube-icon ${className}`} style={{ fontSize: size }} {...props}>◆</span>;
}

export const Activity = Icon;
export const AlertTriangle = Icon;
export const ArrowDownRight = Icon;
export const ArrowUpRight = Icon;
export const BarChart3 = Icon;
export const Bot = Icon;
export const Cable = Icon;
export const CheckCircle2 = Icon;
export const ChevronRight = Icon;
export const CircleDollarSign = Icon;
export const Clock3 = Icon;
export const Gauge = Icon;
export const LockKeyhole = Icon;
export const Pause = Icon;
export const Play = Icon;
export const RefreshCw = Icon;
export const ShieldCheck = Icon;
export const SlidersHorizontal = Icon;
export const Terminal = Icon;
export const WalletCards = Icon;
export const Wifi = Icon;
export const XCircle = Icon;
