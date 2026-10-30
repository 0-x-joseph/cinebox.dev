import type { Metadata } from "next";
import { LegalPage, type LegalSection } from "@/components/legal/legal-page";

export const metadata: Metadata = {
  title: "Terms of Service | CineBox",
  description: "Terms for using CineBox, its discovery tools, and community features.",
  robots: { index: false, follow: true },
};

const sections: LegalSection[] = [
  {
    title: "Using CineBox",
    paragraphs: [
      "CineBox helps you discover movies and TV shows, organize watchlists, share opinions, connect with other members, and explore recommendations. These terms describe the rules for using the website and its features. If you do not agree with the terms, please stop using the service.",
      "You must be legally able to agree to these terms. If you need permission from a parent or guardian under the laws where you live, obtain that permission before creating an account.",
    ],
  },
  {
    title: "Your account",
    paragraphs: [
      "Provide accurate account information and keep your sign-in details secure. Do not share your password, impersonate another person, or use an account without permission. You are responsible for activity you authorize through your account. If you suspect unauthorized access, change your password and review your security settings.",
    ],
  },
  {
    title: "Respectful and lawful use",
    paragraphs: [
      "Use CineBox respectfully. Do not post unlawful content, threaten or harass others, share someone’s private information without permission, send spam, or infringe intellectual property rights.",
      "Do not attempt to bypass access controls, interfere with the service, introduce malicious software, or collect other members’ information without authorization.",
    ],
  },
  {
    title: "Content you share",
    paragraphs: [
      "You retain ownership of content you create. By submitting content, you give CineBox a non-exclusive permission to store, process, and display it as needed to provide the features you use, subject to your visibility settings. This permission does not transfer ownership of your content.",
      "Only share content you have the right to use. Other members may see or copy material you make public, so consider carefully what you post. Messages can be saved or shared by their recipients.",
    ],
  },
  {
    title: "Movie information and AI recommendations",
    paragraphs: [
      "Movie details, artwork, ratings, and links may come from third parties. Their respective owners retain their rights. A title appearing on CineBox does not mean CineBox provides streaming access or a license to watch it.",
      "Recommendations and AI responses are provided for discovery and general information. They can be incomplete, inaccurate, or out of date. Verify information that matters to you, and avoid entering sensitive personal information into AI chat.",
    ],
  },
  {
    title: "Availability and external services",
    paragraphs: [
      "Features may change or become temporarily unavailable because of maintenance, updates, or technical problems. CineBox does not guarantee uninterrupted access or that every item of information will be accurate.",
      "External websites and sign-in providers have their own terms and privacy practices. Review those documents when using their services.",
    ],
  },
  {
    title: "Restrictions and ending use",
    paragraphs: [
      "CineBox may restrict access or remove content when reasonably necessary to address misuse, security risks, unlawful activity, or violations of these terms. Where appropriate and permitted, the reason should be communicated to the affected member.",
      "You may stop using CineBox at any time. Stopping use or signing out does not automatically delete your account or stored information. See the Privacy Policy for information about your data and available controls.",
    ],
  },
  {
    title: "Responsibility and your legal rights",
    paragraphs: [
      "Use reasonable care when relying on information or interacting with other members. To the extent permitted by applicable law, CineBox is provided on an as-available basis without guarantees about suitability for a particular purpose.",
      "Nothing in these terms excludes liability that cannot legally be excluded or limits mandatory consumer or privacy rights. Any dispute remains subject to the laws and courts that apply to you under mandatory law.",
    ],
  },
  {
    title: "Updates and questions",
    paragraphs: [
      "Changes to these terms will be reflected on this page with an updated date. Material changes should be brought to your attention where required by applicable law.",
      "Operator identity and a contact address for questions about these terms are pending confirmation for the final version.",
    ],
  },
];

export default function TermsPage() {
  return (
    <LegalPage
      title="Terms of Service"
      introduction="A few clear rules to help keep CineBox useful, welcoming, and respectful for everyone."
      sections={sections}
    />
  );
}
