import type { ApiClient, Versioned } from '../../api/client';
import type { Line, Source } from '../../api/schemas';
import { viewerTimeZone } from '../../lib/time';

export interface SaveInput {
  /** The source being edited, with the ETag it was read with; undefined when creating a new source. */
  readonly existing: Versioned<Source> | undefined;
  readonly sampleId: string;
  readonly name: string;
  readonly line: Line;
}

/**
 * Edit uses the ETag the draft was started from, so a change made elsewhere is refused (412) instead of being
 * silently overwritten. Creating a source needs a name and the viewer's time zone.
 */
export function saveLine(api: ApiClient, input: SaveInput): Promise<Versioned<Source>> {
  if (input.existing) {
    return api.updateLine(input.existing.value.sourceId, input.line, input.existing.etag ?? '"0"');
  }
  return api.createSource({
    name: input.name,
    sampleId: input.sampleId,
    timezone: viewerTimeZone(),
    line: input.line,
  });
}
