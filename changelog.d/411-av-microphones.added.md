`av.microphones` works out each microphone's pickup zone at a seated talker (a ceiling
microphone's cone, or a table, body or hand microphone's reach), finds the seats no microphone
reaches, checks gain before feedback by the potential and needed acoustic gain equations, and
draws a microphone plan, from the new `data/av_microphones.toml`, with a how-to, *Place
microphones and check for feedback* (#411).
