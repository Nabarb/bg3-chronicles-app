// The open tab of the snapshot view, kept while moving between snapshots and pages.
export const tabs = ['party', 'quests', 'approval', 'inventory', 'flags', 'dialogs', 'world', 'json', 'export'] as const
export type Tab = (typeof tabs)[number]

let current = $state<Tab>('party')

export const tab = {
  get current(): Tab {
    return current
  },
  set current(value: Tab) {
    current = value
  },
}
