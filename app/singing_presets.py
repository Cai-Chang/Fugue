"""Generation prompts, not deterministic vocal-expression controls."""
CONTRAST=('Mandarin Chinese pop song, expressive warm resonant male lead, fully sung connected legato melodic phrases, natural vibrato on held phrase endings. '
          'Piano and clean electric guitar introduce a memorable two-bar instrumental motif. '
          'Verse: intimate storytelling singing, rhythmic piano arpeggios and warm bass. '
          'Pre-chorus: rising vocal intensity, building strings and drum fill. '
          'Chorus: confident open resonant singing with a clear melodic lift, full live drums, stronger bass, wide guitars and luminous strings, emotionally uplifting with strong phrase accents. '
          '{bpm} BPM score tempo with relaxed half-time drum groove near {half_bpm} BPM, distinct verse and chorus dynamics, polished full-band arrangement.')
TENOR=CONTRAST.replace('expressive warm resonant male lead','expressive bright male tenor singing in a clear high singing register A3 to G4, ringing chest and mixed voice, strong projected melodic singing')
PRESETS={'contrast':CONTRAST}

# Exact style used in the accepted-for-direction A/B auditions.
PRESETS["lyrics_demo"]='Mandarin Chinese pop ballad with gentle electronic production, expressive warm resonant male lead singing the provided lyrics. Natural flowing melodic singing within each phrase, audible phrase-ending breaths, lyrical sustained vowels and expressive dynamics. Intimate storytelling verses, rising pre-chorus, uplifting open chorus with a memorable melodic hook. Piano, clean electric guitar, warm bass, live drums and strings, restrained verse arrangement building into a rich full-band chorus. 88 BPM, 4/4, short instrumental intro, concise transitions, target total song length around three to four minutes. Keep all lyric sections in order, no extra repeated chorus; spoken-word delivery only for the final Outro.'
