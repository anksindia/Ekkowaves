export function shouldOpenDevTools(
  environment: Record<string, string | undefined> = process.env,
): boolean {
  return environment.EkkoWaves_OPEN_DEVTOOLS === '1';
}
