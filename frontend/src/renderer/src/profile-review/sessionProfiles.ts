import type { ProfileAdapter, ProfileOption } from '../parsing-profile/types.ts'

// 앱 메모리 전용. DB/파일/localStorage에 프로파일이나 샘플 이름을 저장하지 않는다.
export function createSessionProfileStore(base: ProfileAdapter) {
  const profiles = new Map<string, ProfileOption>()
  const adapter: ProfileAdapter = { ...base, async listProfiles(...args) {
    const result = await base.listProfiles(...args)
    return { ...result, profiles: [...result.profiles.filter(item => !profiles.has(item.id)), ...structuredClone([...profiles.values()])] }
  } }
  return { adapter, add(profile: ProfileOption) { profiles.set(profile.id, structuredClone(profile)) } }
}
