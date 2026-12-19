import { Badge } from "@astryxdesign/core/Badge";
import { Button } from "@astryxdesign/core/Button";
import { EmptyState } from "@astryxdesign/core/EmptyState";
import { Heading } from "@astryxdesign/core/Heading";
import { Skeleton } from "@astryxdesign/core/Skeleton";
import { Text } from "@astryxdesign/core/Text";
import { AlertCircle } from "lucide-react";
import type { ReactNode } from "react";

import { statusText } from "../labels";

/**
 * Badges mark exceptional states only. A finished job reads as plain text;
 * failure is gray so it never collides with the red used for hate data.
 */
export function StatusLabel({ status }: { status: string }) {
  const text = statusText(status);
  switch (status) {
    case "running":
      return <Badge variant="blue" label={text} />;
    case "pending":
      return <Badge variant="neutral" label={text} />;
    case "partial_success":
      return <Badge variant="yellow" label={text} />;
    case "failed":
      return <Badge variant="neutral" label={text} icon={<AlertCircle size={12} aria-hidden />} />;
    default:
      return <Text type="supporting">{text}</Text>;
  }
}

export function PageHeader({ title, description, children }: { title: ReactNode; description?: ReactNode; children?: ReactNode }) {
  return (
    <header className="hs-page-header">
      <div>
        <Heading level={1}>{title}</Heading>
        {description && <Text type="supporting" as="p">{description}</Text>}
      </div>
      {children}
    </header>
  );
}

export function SectionHeader({ title, children, level = 2 }: { title: ReactNode; children?: ReactNode; level?: 2 | 3 }) {
  return (
    <div className="hs-section-header">
      <Heading level={level}>{title}</Heading>
      {children}
    </div>
  );
}

/* ---------- Skeletons: the shape of what is coming, while it loads ---------- */

/** Wraps skeleton shapes: one status line for screen readers, the shapes hidden from them. */
export function SkeletonBlock({ label, className, children }: { label: string; className?: string; children: ReactNode }) {
  return (
    <div className={["hs-skeleton", className].filter(Boolean).join(" ")} role="status" aria-busy="true">
      <span className="hs-visually-hidden">{label}</span>
      <div aria-hidden="true">{children}</div>
    </div>
  );
}

/** Text lines of staggered width. */
export function SkeletonLines({ count = 3, height = 16, start = 0 }: { count?: number; height?: number; start?: number }) {
  const widths = ["100%", "92%", "96%", "78%", "88%", "64%"];
  return (
    <div className="hs-skeleton-lines">
      {Array.from({ length: count }, (_, index) => (
        <Skeleton key={index} index={start + index} radius={0} height={height} width={index === count - 1 && count > 1 ? "58%" : widths[index % widths.length]} />
      ))}
    </div>
  );
}

/** A page-shaped placeholder: a title, a supporting line and a few blocks of text. */
export function LoadingState({ label }: { label: string }) {
  return (
    <SkeletonBlock label={label} className="hs-skeleton-page">
      <Skeleton radius={0} height={44} width="62%" />
      <Skeleton radius={0} height={16} width="34%" index={1} />
      <div className="hs-skeleton-gap" />
      <SkeletonLines count={4} start={2} />
      <div className="hs-skeleton-gap" />
      <SkeletonLines count={3} start={6} />
    </SkeletonBlock>
  );
}

export function ErrorState({ message, actionLabel = "새 분석 시작", actionHref = "/" }: { message: string; actionLabel?: string; actionHref?: string }) {
  return (
    <div className="hs-state" role="alert">
      <EmptyState
        title={message}
        icon={<AlertCircle size={28} aria-hidden />}
        actions={<Button label={actionLabel} href={actionHref} />}
      />
    </div>
  );
}
