"""Japanese text -> the sound symbols the Kokoro voice model was trained on.

pyopenjtalk works out how each word is read; the kana-to-sound table and the rules
for っ, ん and ー follow misaki's cutlet.py (Apache License 2.0, https://github.com/hexgrad/misaki),
itself adapted from cutlet (MIT License, https://github.com/polm/cutlet).
"""
import re

import pyopenjtalk

SOUNDS = dict(pair.split("=") for pair in """
    ぁ=a あ=a ぃ=i い=i ぅ=ɯ う=ɯ ぇ=e え=e ぉ=o お=o
    か=ka が=ɡa き=kʲi ぎ=ɡʲi く=kɯ ぐ=ɡɯ け=ke げ=ɡe こ=ko ご=ɡo
    さ=sa ざ=ʣa し=ɕi じ=ʥi す=sɨ ず=zɨ せ=se ぜ=ʣe そ=so ぞ=ʣo
    た=ta だ=da ち=ʨi ぢ=ʥi つ=ʦɨ づ=zɨ て=te で=de と=to ど=do
    な=na に=ɲi ぬ=nɯ ね=ne の=no は=ha ば=ba ぱ=pa ひ=çi び=bʲi
    ぴ=pʲi ふ=ɸɯ ぶ=bɯ ぷ=pɯ へ=he べ=be ぺ=pe ほ=ho ぼ=bo ぽ=po
    ま=ma み=mʲi む=mɯ め=me も=mo ゃ=ja や=ja ゅ=jɯ ゆ=jɯ ょ=jo
    よ=jo ら=ɾa り=ɾʲi る=ɾɯ れ=ɾe ろ=ɾo ゎ=βa わ=βa ゐ=i ゑ=e
    を=o ゔ=vɯ ゕ=ka ゖ=ke ヷ=va ヸ=vʲi ヹ=ve ヺ=vo いぇ=je うぃ=βi
    うぇ=βe うぉ=βo きぇ=kʲe きゃ=kʲa きゅ=kʲɨ きょ=kʲo ぎゃ=ɡʲa ぎゅ=ɡʲɨ ぎょ=ɡʲo くぁ=kᵝa
    くぃ=kᵝi くぇ=kᵝe くぉ=kᵝo ぐぁ=ɡᵝa ぐぃ=ɡᵝi ぐぇ=ɡᵝe ぐぉ=ɡᵝo しぇ=ɕe しゃ=ɕa しゅ=ɕɨ
    しょ=ɕo じぇ=ʥe じゃ=ʥa じゅ=ʥɨ じょ=ʥo ちぇ=ʨe ちゃ=ʨa ちゅ=ʨɨ ちょ=ʨo ぢゃ=ʥa
    ぢゅ=ʥɨ ぢょ=ʥo つぁ=ʦa つぃ=ʦʲi つぇ=ʦe つぉ=ʦo てぃ=tʲi てゅ=tʲɨ でぃ=dʲi でゅ=dʲɨ
    とぅ=tɯ どぅ=dɯ にぇ=ɲe にゃ=ɲa にゅ=ɲɨ にょ=ɲo ひぇ=çe ひゃ=ça ひゅ=çɨ ひょ=ço
    びゃ=bʲa びゅ=bʲɨ びょ=bʲo ぴゃ=pʲa ぴゅ=pʲɨ ぴょ=pʲo ふぁ=ɸa ふぃ=ɸʲi ふぇ=ɸe ふぉ=ɸo
    ふゅ=ɸʲɨ ふょ=ɸʲo みゃ=mʲa みゅ=mʲɨ みょ=mʲo りゃ=ɾʲa りゅ=ɾʲɨ りょ=ɾʲo ゔぁ=va ゔぃ=vʲi
    ゔぇ=ve ゔぉ=vo ゔゅ=bʲɨ ゔょ=bʲo
""".split())
MARKS = {"。": ".", "．": ".", "、": ",", "，": ",", "？": "?", "?": "?", "！": "!", "!": "!", "…": "…", "・": " "}
SMALL = "ゃゅょぁぃぅぇぉ"


def kana_sounds(word):
    """Sounds for one word given in katakana or hiragana."""
    word = "".join(chr(ord(c) - 96) if "ァ" <= c <= "ヶ" else c for c in word)
    out, i = "", 0
    while i < len(word):
        c, after = word[i], word[i + 1:i + 2]
        if after and c + after in SOUNDS:
            out += SOUNDS[c + after]
            i += 2
            continue
        if c == "ー":
            out += "ː"
        elif c == "っ":
            out += "ʔ"
        elif c == "ん":
            first = SOUNDS.get(after, " ")[0]
            out += ("m" if first in "mpb" else "ŋ" if first in "kɡ" else "ɲ" if first in "ɲʨʥ"
                    else "n" if first in "ntdɾz" else "ɴ")
        elif after and after in SMALL and c in SOUNDS:
            out += SOUNDS[c][:-1] + SOUNDS[after]
            i += 1
        else:
            out += SOUNDS.get(c, "")
        i += 1
    return out


def sounds(text):
    out = ""
    for word in pyopenjtalk.run_frontend(text):
        mark = MARKS.get(word["string"])
        if mark:
            out = out.rstrip() + mark + " "
            continue
        s = kana_sounds(word["pron"].replace("’", ""))
        if s:
            out += s + " "
    return re.sub(r"\s+", " ", out).strip()
