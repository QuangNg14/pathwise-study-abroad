import type { Metadata } from "next";
import Link from "next/link";
import { LEGAL_CONTACT, LegalPage, fillNodes } from "@/components/legal/LegalPage";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getDictionary();
  return { title: t("legal.delete.metaTitle"), description: t("legal.delete.metaDescription") };
}

const c = LEGAL_CONTACT;

export default async function AccountDeletePage({
  searchParams,
}: {
  searchParams: Promise<{ deleted?: string }>;
}) {
  const { deleted } = await searchParams;
  const { t, locale } = await getDictionary();
  const settingsLink = <Link className="underline" href="/settings">{t("legal.link.settings")}</Link>;
  return (
    <LegalPage
      locale={locale}
      title={t("legal.delete.title")}
      updated="2026-10-08"
      sections={[
        ...(deleted
          ? [
              {
                heading: t("legal.delete.done.heading"),
                body: <p role="status">{t("legal.delete.done.body")}</p>,
              },
            ]
          : []),
        {
          heading: t("legal.delete.app.heading"),
          body: (
            <ol className="list-decimal space-y-1 pl-5">
              <li>
                {fillNodes(t("legal.delete.app.signIn"), {
                  link: <Link className="underline" href="/sign-in">pathwiseprep.com</Link>,
                })}
              </li>
              <li>{fillNodes(t("legal.delete.app.settings"), { settings: settingsLink })}</li>
              <li>{t("legal.delete.app.confirm")}</li>
            </ol>
          ),
        },
        {
          heading: t("legal.delete.email.heading"),
          body: (
            <p>
              {fillNodes(t("legal.delete.email.body"), {
                email: <a className="underline" href={`mailto:${c.privacyEmail}`}>{c.privacyEmail}</a>,
              })}
            </p>
          ),
        },
        {
          heading: t("legal.delete.deleted.heading"),
          body: (
            <ul className="list-disc space-y-1 pl-5">
              <li>{t("legal.delete.deleted.account")}</li>
              <li>{t("legal.delete.deleted.resumes")}</li>
              <li>{t("legal.delete.deleted.activity")}</li>
              <li>{t("legal.delete.deleted.consents")}</li>
            </ul>
          ),
        },
        {
          heading: t("legal.delete.kept.heading"),
          body: <p>{t("legal.delete.kept.body")}</p>,
        },
        {
          heading: t("legal.delete.download.heading"),
          body: (
            <p>
              {fillNodes(t("legal.delete.download.body"), {
                settings: settingsLink,
                email: <a className="underline" href={`mailto:${c.supportEmail}`}>{c.supportEmail}</a>,
              })}
            </p>
          ),
        },
      ]}
    />
  );
}
