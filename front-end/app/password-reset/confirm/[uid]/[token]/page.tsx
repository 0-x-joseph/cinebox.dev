import { AuthExperience } from "@/components/auth/auth-experience";

export default async function ResetPasswordPage({
  params,
}: {
  params: Promise<{ uid: string; token: string }>;
}) {
  const { uid, token } = await params;
  return <AuthExperience initialMode="reset" uid={uid} token={token} />;
}
