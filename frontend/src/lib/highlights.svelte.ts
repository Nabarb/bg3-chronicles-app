// The highlights of a session (M4-09): their tags, and a count of the changes made in this page,
// which the views that draw them read to load them again.
export const TAGS = ['funny', 'epic', 'drama', 'fail'] as const
export type Tag = (typeof TAGS)[number]

let count = $state(0)
export const highlights = {
  get changes(): number {
    return count
  },
  changed(): void {
    count += 1
  },
}
