import type { Metadata } from "next";
import Link from "next/link";
import { LEGAL_CONTACT, LegalPage, fillNodes } from "@/components/legal/LegalPage";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getDictionary();
  return { title: t("legal.terms.metaTitle"), description: t("legal.terms.metaDescription") };
}

const c = LEGAL_CONTACT;

export default async function TermsPage() {
  const { t, locale } = await getDictionary();
  const supportEmail = <a className="underline" href={`mailto:${c.supportEmail}`}>{c.supportEmail}</a>;
  return (
    <LegalPage
      locale={locale}
      title={t("legal.terms.title")}
      updated="2026-10-08"
      sections={[
        {
          heading: t("legal.terms.agreement.heading"),
          body: <p>{t("legal.terms.agreement.body", { entity: c.entity })}</p>,
        },
        {
          heading: t("legal.terms.account.heading"),
          body: <p>{t("legal.terms.account.body")}</p>,
        },
        {
          heading: t("legal.terms.content.heading"),
          body: <p>{t("legal.terms.content.body")}</p>,
        },
        {
          heading: t("legal.terms.ai.heading"),
          body: <p>{t("legal.terms.ai.body")}</p>,
        },
        {
          heading: t("legal.terms.payments.heading"),
          body: (
            <p>
              {fillNodes(t("legal.terms.payments.body"), {
                refundPolicy: <Link className="underline" href="/refund">{t("legal.nav.refund")}</Link>,
              })}
            </p>
          ),
        },
        {
          heading: t("legal.terms.use.heading"),
          body: (
            <ul className="list-disc space-y-1 pl-5">
              <li>{t("legal.terms.use.scraping")}</li>
              <li>{t("legal.terms.use.reselling")}</li>
              <li>{t("legal.terms.use.unlawful")}</li>
            </ul>
          ),
        },
        {
          heading: t("legal.terms.links.heading"),
          body: <p>{t("legal.terms.links.body")}</p>,
        },
        {
          heading: t("legal.terms.reporting.heading"),
          body: <p>{fillNodes(t("legal.terms.reporting.body"), { email: supportEmail })}</p>,
        },
        {
          heading: t("legal.terms.termination.heading"),
          body: (
            <p>
              {fillNodes(t("legal.terms.termination.body"), {
                deletePage: <Link className="underline" href="/account/delete">{t("legal.terms.termination.deleteLink")}</Link>,
              })}
            </p>
          ),
        },
        {
          heading: t("legal.terms.liability.heading"),
          body: <p>{t("legal.terms.liability.body")}</p>,
        },
        {
          heading: t("legal.terms.contact.heading"),
          body: <p>{fillNodes(t("legal.terms.contact.body"), { email: supportEmail })}</p>,
        },
      ]}
    />
  );
}
