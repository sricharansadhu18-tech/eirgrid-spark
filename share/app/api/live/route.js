import { loadDay } from "../../../lib/dashboard"

export const dynamic = "force-dynamic"

export async function GET() {
  try {
    const readings = await loadDay()
    return Response.json(readings, {
      headers: { "cache-control": "no-store" },
    })
  } catch {
    return Response.json(
      { error: "The Smart Grid Dashboard did not answer." },
      { status: 502, headers: { "cache-control": "no-store" } },
    )
  }
}
