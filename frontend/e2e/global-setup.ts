import { clerkSetup } from "@clerk/testing/playwright";
import { clerkTestingEnabled } from "./support/clerk";

// Runs once in the runner process, so the testing token it exports reaches every worker.
export default async function globalSetup(): Promise<void> {
  if (clerkTestingEnabled()) await clerkSetup({ dotenv: false });
}