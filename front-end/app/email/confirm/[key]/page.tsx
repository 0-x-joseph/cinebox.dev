import { AuthExperience } from "@/components/auth/auth-experience";

export default async function VerifyEmailPage({ params }: { params: Promise<{ key: string }> }) {
  const { key } = await params;
  // Route parameters can retain percent-encoded separators in signed email keys.
  let verificationKey = "";
  try {
    verificationKey = decodeURIComponent(key);
  } catch {
    // The form reports an incomplete link and offers a fresh verification email.
  }
  return <AuthExperience initialMode="verify" verificationKey={verificationKey} />;
}
