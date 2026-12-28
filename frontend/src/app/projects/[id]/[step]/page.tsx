import { notFound } from "next/navigation";
import { MediaStep } from "@/components/media-step";
import { kindFromSlug } from "@/lib/media-kinds";

export default async function StepPage({ params }: PageProps<"/projects/[id]/[step]">) {
  const kind = kindFromSlug((await params).step);
  if (!kind) notFound();
  return <MediaStep key={kind} kind={kind} />;
}
