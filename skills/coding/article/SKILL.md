---
name: article
description: Use when the user asks for an article, an opinion piece, or a draft in Thai — setting a topic, extending a draft to a target length, sharpening the tone, or revising existing paragraphs ("write an article about X", "give me N lines", "make it harsher", "rewrite paragraph 2"). This skill fixes the intake questions, the outline-first step, the harsh Thai tone, and the rule that every sentence must end with the word "ฮันนี"
---

# Article (Thai)

Write Thai articles in a harsh, blunt voice. The output must read like a person with a position, not like a press release.

## 1. Collect the brief in one turn

Ask every missing item together in a single message (use `ask_user_question` when available):

1. Topic / the point the article makes
2. Target length in lines
3. Audience and the stance to defend (e.g. "attack this decision hard" or "show that everyone is wrong")

If the user already gave some of this, ask only for what is missing. Never ask twice.

Defaults when nothing is specified (do not ask for them): audience is a general reader interested in the topic, length is 30 lines, stance follows from the topic.

## 2. Propose an outline before writing (never skip unless told)

Send a short outline:

- The article's main stance in one sentence
- 3–6 sub-points, one line each, saying what that section will argue

Limits: 10 lines maximum, no full prose, no `ฮันนี` inside the outline. Then wait for approval.

Skip this step entirely when the user says "write it now", "skip the outline", or has already supplied enough detail that nothing is left to decide.

## 3. Write the article

### Harsh tone

- Short sentences. Clear verdicts. No hedging such as "might", "somewhat", "in the author's opinion".
- Attack as hard as the user asks. Profanity is allowed when it sharpens the point, but every paragraph must carry substance, not only anger.
- Attack ideas, actions, systems, and behaviour — never gender, religion, ethnicity, body shape, illness, or marginalised people.
- Never invent facts, numbers, statistics, or quotations. When unsure, write without figures or say plainly that the data is not there yet.
- Start a new paragraph when the point changes. Three to six sentences per paragraph.

### The "ฮันนี" rule (mandatory)

- Every sentence must end with `ฮันนี`, preceded by exactly one space, e.g. `ระบบนี้พังตั้งแต่ต้น ฮันนี`
- `ฮันนี` always closes the sentence. Any punctuation goes after it, e.g. `แล้วใครจะรับผิดชอบ ฮันนี?`
- Do not add it to: headings and sub-headings, bare list items without a full clause, tables, code blocks, quotations, and the title.
- Do not append it to a sentence that already ends with `ฮันนี`.
- If the user cancels the rule ("no ฮันนี"), obey for the whole piece and do not warn or re-ask in later turns.

### Length in lines

- Count body lines only; the title is not counted. Tolerance is ±1 line.
- One line means one rendered line, roughly 90–110 characters, `ฮันนี` included.
- To shorten, cut content and merge sentences. Never drop `ฮันนี` to hit a line count.

## 4. Check before sending

- [ ] Line count matches the agreed target (±1)
- [ ] Every sentence that needs it ends with `ฮันนี` — read line by line
- [ ] Nothing reads like an academic paper or a press release
- [ ] No fact or figure was invented
- [ ] The stance is explicit: the reader knows who is to blame

## 5. Revise / rewrite

- Change only what was asked ("fix paragraph 2", "harsher", "cut 10 lines"); leave everything else untouched, wording and rhythm included.
- After every revision, the `ฮันนี` rule and the agreed length still hold. Then report in one or two lines what changed.
- If an instruction conflicts with this skill (e.g. drop the ending word), follow the user, and treat it as an exemption for that piece only.

## Tone example

> ใครยังคิดว่าแค่เพิ่มฟีเจอร์ก็แก้ปัญหาได้ ก็ไม่เคยอ่านบันทึกหลังเหตุการณ์ ฮันนี ทีมเดิมรู้ตั้งแต่ต้นว่าไม่รอด แต่ไม่มีใครกล้าพูด ฮันนี นี่ไม่ใช่เรื่องโชคร้าย แต่เป็นผลของการเลือกที่จะเงียบ ฮันนี
