import Link from "next/link";

export function Logo({ href = "/" }: { href?: string }) {
  return (
    <Link href={href} className="type-wide rounded-sm text-xl leading-none">
      twiggy<span className="text-primary">genie</span>
    </Link>
  );
}
