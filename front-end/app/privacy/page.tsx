import type { Metadata } from "next";
import { LegalPage, type LegalSection } from "@/components/legal/legal-page";

export const metadata: Metadata = {
  title: "Privacy Policy | CineBox",
  description: "Learn about information used by CineBox and the privacy controls available to you.",
  robots: { index: false, follow: true },
};

const sections: LegalSection[] = [
  {
    title: "About this policy",
    paragraphs: [
      "This policy describes the information used by CineBox’s account, discovery, community, and chat features. It covers CineBox itself; external websites and services have their own privacy policies.",
      "The legal name and contact details of the operator responsible for your information must be added before this policy is finalized.",
    ],
  },
  {
    title: "Information you provide",
    paragraphs: [
      "Depending on the features you use, you may provide a username, email address, sign-in credentials, profile photo, biography, preferences, and other profile details. When you choose a supported third-party sign-in option, that provider supplies the account information authorized through its sign-in process.",
      "CineBox also processes the content and activity you submit, such as watchlists, ratings, posts, replies, follows, messages, and AI chat conversations. Avoid including sensitive information about yourself or others in posts or prompts.",
    ],
  },
  {
    title: "How information is used",
    paragraphs: [
      "Account information supports registration, authentication, account recovery, and profile settings. Watchlists, ratings, and preferences support your library and personalized recommendations. Community content and messages support the social features you choose to use. AI prompts and conversation context are sent to the chat service to generate responses.",
      "Security-related information supports session protection and abuse prevention. The final policy must confirm any server logs or additional analytics collected, their purposes, and the applicable legal bases for processing.",
    ],
  },
  {
    title: "What other members can see",
    paragraphs: [
      "Information you publish through public profiles, shared collections, or community discussions can be visible to other people according to the feature and your settings. Profile privacy controls are available in your account. Review visibility before sharing.",
      "Direct messages are delivered to the intended conversation participants. Recipients may retain or share what they receive. Making your profile private does not undo copies other people have already made.",
    ],
  },
  {
    title: "Cookies and browser storage",
    paragraphs: [
      "CineBox uses cookies for authentication and protection against forged requests. The website also uses browser storage for features such as remembering that you have seen the introduction, coordinating sign-in state, theme preferences, and caching AI conversation history.",
      "You can manage cookies and site storage in your browser. Blocking or clearing them may sign you out or reset saved preferences. Clearing browser storage does not itself delete information held by the service. On shared devices, sign out and clear site data when appropriate.",
    ],
  },
  {
    title: "Service providers and external links",
    paragraphs: [
      "Using hosting, authentication, email, media, or AI functionality can involve external services processing information needed for that feature. External links take you to services whose own privacy practices apply.",
      "The final version must identify the actual providers or recipient categories, what information is shared with them, any international transfers and safeguards, and any advertising, sale, or model-training uses. Those arrangements cannot be confirmed from the website interface alone.",
    ],
  },
  {
    title: "Storage, retention, and security",
    paragraphs: [
      "Account content and history may be stored by the service, and some information is also cached in your browser. Retention periods for accounts, conversations, security records, backups, and exports must be confirmed in the final version, including what happens after a deletion request.",
      "CineBox uses session and account security controls, but no online service can promise complete protection against every risk. Keep your password private and use the security options available in your account.",
    ],
  },
  {
    title: "Your choices and rights",
    paragraphs: [
      "You can edit supported profile details, change your profile visibility, manage blocked accounts, and use the available account security controls. The account area also includes personal data export tools.",
      "Depending on the law that applies to you, you may have rights to access, correct, delete, or obtain a copy of your information, restrict or object to processing, and withdraw consent where processing relies on it. These rights can be subject to legal conditions. You may also be entitled to complain to your local data protection authority.",
      "A working privacy contact and instructions for requests that cannot be completed through account settings must be added before publication. Signing out does not constitute an account deletion request.",
    ],
  },
  {
    title: "Updates to this policy",
    paragraphs: [
      "This page should be updated whenever CineBox’s data practices change. The date above identifies the latest revision. Where required, material changes should also be communicated directly to affected users.",
    ],
  },
];

export default function PrivacyPage() {
  return (
    <LegalPage
      title="Privacy Policy"
      introduction="Your movie life is personal. Here is how CineBox’s features use your information and where you can manage your choices."
      sections={sections}
    />
  );
}
