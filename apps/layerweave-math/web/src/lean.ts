function color(v: string) {
  if (v.startsWith('--') || v.startsWith('/-')) return 'comment'
  if (v.startsWith('"')) return 'str'
  if (/^\d/.test(v)) return 'num'
  if (
    /^(def|theorem|lemma|by|with|import|inductive|fun|match|where|example|have|let|do|if|then|else|in|structure|namespace|end|variable|class|instance|→|∀|∃)$/.test(
      v,
    )
  )
    return 'kw'
  if (
    /^(rw|induction|simp|intro|apply|rfl|calc|exact|omega|linarith|constructor|cases|ring|simp_all|norm_num|refine|obtain|show|ext|decide|trivial)$/.test(
      v,
    )
  )
    return 'tactic'
  if (/^[A-Z]/.test(v)) return 'type'
  return ''
}

export function tokenize(line: string) {
  const tokens = line.match(/--.*|\/-.*?-\/|"(?:[^"\\]|\\.)*"|[\p{L}_][\p{L}\p{N}_'.]*|\d+|\s+|./gu) || []
  return tokens.map((t, j) => ({
    v: t,
    c: /^(def|theorem|lemma|structure)$/.test(tokens[j - 2]) ? 'decl' : color(t),
  }))
}
