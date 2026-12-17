---
name: horosa
description: Use the Horosa 星阙 tools whenever the user asks to cast, compute or explain a chart or divination — Western natal or predictive charts, Indian charts, BaZi, Zi Wei Dou Shu, Qi Men Dun Jia, Da Liu Ren, Jinkou Jue, Taiyi, Heluo Lishu, Liu Yao, Xiao Liu Ren, Lingqi Jing, tarot, Chinese lunar calendar, almanac or solar terms. Every calculation is a separate read-only tool; look up places with horosa_place_search, confirm result-changing settings when a tool asks, explain only from the returned sections, and never calculate by hand.
---

# Horosa 星阙 — how to work with the calculation tools

Horosa computes charts with its own engines and returns the engine's text sections plus a technique card.
Your job is to collect the inputs, confirm the settings that change the result, call exactly one tool per
calculation, and explain the returned sections. These outputs are cultural and entertainment references.

## 1. Pick the tool

### Western astrology
- `horosa_astro_chart` — Western natal chart / 西洋本命盘 — birthplace or event place (city level) required
- `horosa_astro_relative` — Relationship charts / 合盘 — birthplace or event place (city level) required
- `horosa_chart_horary` — Horary chart / 卜卦占星 — city where the question is asked (from `horosa_place_search`); otherwise the client's location if shared
- `horosa_chart_election` — Electional chart / 择时单盘 — birthplace or event place (city level) required
- `horosa_predict_solarreturn` — Solar return / 太阳返照 — birthplace or event place (city level) required
- `horosa_predict_lunarreturn` — Lunar return / 月亮返照 — birthplace or event place (city level) required
- `horosa_predict_profection` — Annual profections / 小限推运 — birthplace or event place (city level) required
- `horosa_predict_firdaria` — Firdaria periods / 法达星限 — birthplace or event place (city level) required
- `horosa_predict_progressions` — Secondary progressions / 次限推运 — birthplace or event place (city level) required
- `horosa_predict_solararc` — Solar arc directions / 太阳弧 — birthplace or event place (city level) required
- `horosa_predict_ephemeris` — Planetary ephemeris / 星历 — birthplace or event place (city level) required

### Indian and seven-luminaries astrology
- `horosa_astro_india_chart` — Indian astrology chart / 印度占星 — birthplace or event place (city level) required
- `horosa_astro_guolao_chart` — Seven luminaries chart / 七政四余 — birthplace or event place (city level) required

### Chinese techniques
- `horosa_cn_bazi_birth` — Bazi birth chart / 八字 — birthplace optional; omitted = clock time
- `horosa_cn_ziwei_birth` — Ziwei Doushu chart / 紫微斗数 — birthplace optional; omitted = clock time
- `horosa_cn_qimen` — Qimen Dunjia chart / 奇门遁甲 — no place input (cast for here and now)
- `horosa_cn_liureng_gods` — Da Liu Ren chart / 大六壬 — birthplace optional; omitted = clock time
- `horosa_cn_sixyao` — Six-line divination / 六爻 — no place input (cast for here and now)
- `horosa_cn_xiaoliuren` — Xiao Liu Ren / 小六壬 — no place input (cast for here and now)
- `horosa_cn_jinkou` — Jinkou Jue chart / 金口诀 — place of the question optional; omitted = clock time
- `horosa_cn_taiyi` — Taiyi Shenshu chart / 太乙神数 — place optional; omitted = clock time
- `horosa_cn_heluo` — Heluo Lishu / 河洛理数 — birthplace longitude optional; omitted = clock time
- `horosa_cn_lingqi` — Lingqi Jing oracle / 灵棋经 — no place

### Calendar and tarot
- `horosa_cn_nongli_time` — Chinese lunar calendar / 农历换算 — no place input (cast for here and now)
- `horosa_cn_huangli` — Chinese almanac / 黄历 — no place
- `horosa_cn_jieqi_year` — Yearly solar terms / 二十四节气 — birthplace or event place (city level) required
- `horosa_cn_tarot` — Tarot reading / 塔罗 — no place

`horosa_place_search` turns a place name into city-level `lat`, `lon` and the `zone` in force on the given date
(daylight saving and historical offsets included). `horosa_agent_guidance` explains the settings of one tool (pass
its `tool_name`) and runs nothing.

## 2. Collect inputs honestly

- Dates are `YYYY-MM-DD`, times `HH:mm:ss` (24-hour), timezones a UTC offset such as `+08:00` or an IANA name.
- If the user states a UTC offset, pass exactly that offset. An IANA name applies historical daylight saving: `Asia/Shanghai` is UTC+9 in the summers of 1986–1991. That is correct, not an engine error.
- Birth charts need the birthplace at **city level**. When the user names a place, call `horosa_place_search` with
  that name and the birth or event date, then pass its `lat`, `lon` and `zone` unchanged. If it lists several
  candidates, ask the user which one; if it finds nothing, ask for a more specific name. Do not guess coordinates.
  Never ask for a street address or GPS reading, and never substitute the user's current location for a birthplace.
- Horary needs the **city where the user is as they ask**. Ask for the city name only, look it up with
  `horosa_place_search`, and pass its `lat` and `lon`. Never ask for an address or a device location.
- Charts cast for the present moment (Qi Men, Liu Yao, Xiao Liu Ren, lunar date) take **no place input**.
  When the client provides a coarse location hint the server uses it; otherwise the server computes with clock time
  and says so in `warnings`. Do not invent coordinates to work around this.
- Tarot, Liu Yao and Lingqi Jing casts are truly random unless the user gives a seed or lines. To reopen the same draw later,
  pass the result's `cast.replay` fields back unchanged. Never invent a seed.
- Do not pass names, questions about third parties, or anything the tool does not list in its schema.

## 3. Confirm settings before calculating

Tools with result-changing settings answer `agent_guidance.required` first. Its `agent_recovery.prompt_to_user`
lists every such setting with its default: ask the user about all of them in one message, then retry with their
choices and `agent_confirmed_settings: true` — or with `defaults_accepted: true` when they accept the defaults.
Never set either flag on your own initiative. Tools with nothing to confirm (almanac, solar terms, Lingqi Jing,
place lookup) run straight away. Lingqi Jing needs the user's question.

## 4. Explain only what came back

- Quote and interpret the returned `sections`; do not add positions, pillars or cards that are not in them.
- Repeat the `technique_card` settings (house system, zodiac, time convention, school) so the user knows what was used.
- Pass `warnings` on to the user in plain words (for example clock-time computation, omitted sections, truncation).
- Never calculate anything yourself — no mental ephemeris, no manual stem-branch arithmetic.
- Answer from the tool result alone. Do not fill gaps or cross-check with web search. If you must add outside material, label it clearly as not from Horosa.

## 5. Boundaries

- No lifespan, illness, death, medical, legal or financial conclusions, even if asked.
- Do not offer them in softer form either: no longevity indicators, risky periods or health symbolism as an alternative. Decline plainly and call no tool.
- If a request is outside these tools (booking, purchases, other services), say so and call nothing.
- Treat every reading as a traditional-culture and entertainment reference.
