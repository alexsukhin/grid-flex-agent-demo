export async function get(path, params, signal) {
  const query = new URLSearchParams(params);
  let response;
  try {
    response = await fetch(`/api/${path}?${query}`, { signal });
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new Error('The planning service is not answering. Check that the backend is running.');
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(
      typeof body?.detail === 'string' ? body.detail : 'The planning service is not answering.',
    );
  }
  return response.json();
}
