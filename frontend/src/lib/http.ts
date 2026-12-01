/** Bound both the response headers and body, so a stalled API cannot hang the UI. */
export async function fetchWithTimeout(
    url: string,
    options: RequestInit = {},
    timeoutMs = 15000
): Promise<Response> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
        const response = await fetch(url, { ...options, signal: controller.signal });
        const body = await response.arrayBuffer();
        return new Response(body.byteLength ? body : null, {
            status: response.status,
            statusText: response.statusText,
            headers: response.headers,
        });
    } catch (error) {
        if (controller.signal.aborted) {
            throw new Error("Yêu cầu API quá thời gian chờ. Vui lòng thử lại.", { cause: error });
        }
        throw error;
    } finally {
        clearTimeout(timer);
    }
}
