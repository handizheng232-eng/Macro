type PayrollMeanPoint = { timestamp: number; total: number | null | undefined }

/** Draw supplied means unchanged; a missing value/calendar month starts a new segment. */
export function payrollMeanPath(
  points: readonly PayrollMeanPoint[],
  x: (timestamp: number) => number,
  y: (value: number) => number,
): string {
  let previousMonth: number | null = null
  return points.flatMap(({ timestamp, total }) => {
    if (total == null || !Number.isFinite(total)) {
      previousMonth = null
      return []
    }
    const date = new Date(timestamp)
    const month = date.getUTCFullYear() * 12 + date.getUTCMonth()
    const command = previousMonth !== null && month === previousMonth + 1 ? 'L' : 'M'
    previousMonth = month
    return [`${command} ${x(timestamp).toFixed(2)} ${y(total).toFixed(2)}`]
  }).join(' ')
}
