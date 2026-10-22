import type { Metadata } from "next";
import Link from "next/link";
import { LEGAL_CONTACT, LegalPage, fillNodes } from "@/components/legal/LegalPage";
import { CookieSettingsButton } from "@/components/consent/CookieConsent";
import { getDictionary } from "@/lib/i18n-server";
import { TRUST_COPY } from "@/lib/marketing/trust";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getDictionary();
  return { title: t("legal.privacy.metaTitle"), description: t("legal.privacy.metaDescription") };
}

const c = LEGAL_CONTACT;

export default async function PrivacyPage() {
  const { t, locale } = await getDictionary();
  // The English entries are AI_PROCESSORS and AI_DATA_SENT; trust.ts holds their Vietnamese copies.
  const { processors, dataSent } = TRUST_COPY[locale];
  return (
    <LegalPage
      locale={locale}
      title={t("legal.privacy.title")}
      updated="2026-10-18"
      sections={[
        {
          heading: t("legal.privacy.who.heading"),
          body: (
            <p>
              {fillNodes(t("legal.privacy.who.body"), {
                entity: c.entity,
                email: <a className="underline" href={`mailto:${c.privacyEmail}`}>{c.privacyEmail}</a>,
              })}
            </p>
          ),
        },
        {
          heading: t("legal.privacy.collect.heading"),
          body: (
            <ul className="list-disc space-y-1 pl-5">
              <li>{t("legal.privacy.collect.account")}</li>
              <li>{t("legal.privacy.collect.content")}</li>
              <li>{t("legal.privacy.collect.payment")}</li>
              <li>{t("legal.privacy.collect.usage")}</li>
            </ul>
          ),
        },
        {
          heading: t("legal.privacy.use.heading"),
          body: (
            <ul className="list-disc space-y-1 pl-5">
              <li>{t("legal.privacy.use.features")}</li>
              <li>{t("legal.privacy.use.payments")}</li>
              <li>{t("legal.privacy.use.security")}</li>
              <li>{t("legal.privacy.use.messages")}</li>
            </ul>
          ),
        },
        {
          heading: t("legal.privacy.ai.heading"),
          body: (
            <>
              <p>{t("legal.privacy.ai.intro")}</p>
              <ul className="list-disc space-y-1 pl-5">
                {processors.map((p) => (
                  <li key={p.name}>
                    <span className="font-medium text-foreground">{p.name}</span> ({p.location}): {p.use}.
                  </li>
                ))}
              </ul>
              <p>{t("legal.privacy.ai.sentTitle")}</p>
              <ul className="list-disc space-y-1 pl-5">
                {dataSent.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
              <p>{t("legal.privacy.ai.outro")}</p>
            </>
          ),
        },
        {
          heading: t("legal.privacy.providers.heading"),
          body: <p>{t("legal.privacy.providers.body")}</p>,
        },
        {
          heading: t("legal.privacy.talent.heading"),
          body: <p>{t("legal.privacy.talent.body")}</p>,
        },
        {
          heading: t("legal.privacy.consent.heading"),
          body: <p>{t("legal.privacy.consent.body")}</p>,
        },
        {
          heading: t("legal.privacy.cookies.heading"),
          id: "cookies",
          body: (
            <>
              <p>
                {fillNodes(t("legal.privacy.cookies.essential"), {
                  localeCookie: <code>pw-locale</code>,
                  consentEntry: <code>pw-consent</code>,
                })}
              </p>
              <p>{t("legal.privacy.cookies.analytics")}</p>
              <CookieSettingsButton />
            </>
          ),
        },
        {
          heading: t("legal.privacy.retention.heading"),
          body: <p>{t("legal.privacy.retention.body")}</p>,
        },
        {
          heading: t("legal.privacy.rights.heading"),
          body: (
            <p>
              {fillNodes(t("legal.privacy.rights.body"), {
                settings: <Link className="underline" href="/settings">{t("legal.link.settings")}</Link>,
                deleteGuide: <Link className="underline" href="/account/delete">{t("legal.privacy.rights.deleteLink")}</Link>,
                email: <a className="underline" href={`mailto:${c.privacyEmail}`}>{c.privacyEmail}</a>,
              })}
            </p>
          ),
        },
        {
          heading: t("legal.privacy.children.heading"),
          body: <p>{t("legal.privacy.children.body")}</p>,
        },
        {
          heading: t("legal.privacy.changes.heading"),
          body: <p>{t("legal.privacy.changes.body")}</p>,
        },
      ]}
    />
  );
}
