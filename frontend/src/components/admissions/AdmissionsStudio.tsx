"use client";

import { Separator } from "@/components/ui/separator";

import { ActivitiesSection } from "./ActivitiesSection";
import { GateBanner, useAdmissionsStatus } from "./GateBanner";
import { HonorsSection } from "./HonorsSection";

export function AdmissionsStudio() {
  const { data: status } = useAdmissionsStatus();
  const canWrite = !!status?.can_write;
  return (
    <div className="space-y-8">
      <GateBanner status={status} />
      <ActivitiesSection canWrite={canWrite} />
      <Separator />
      <HonorsSection canWrite={canWrite} />
    </div>
  );
}
