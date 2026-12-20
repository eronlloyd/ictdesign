`schematic.av` adds A/V symbols, a box for each device type tabbed with its type (`Source`,
`Display`, `Switcher`, `Transmitter`, `Receiver`, `Encoder`, `Decoder`, `Dsp`, `Amplifier`,
`Speaker`, `Microphone`, `Camera`, `Codec`, `ControlProcessor`, `TouchPanel`,
`RoomScheduler`, `NetworkSwitch`), and links drawn by signal. `schematic.models.from_av_signal`
draws an `av.signal` graph's signal flow: sources at the left, a column per step, each link
routed and labeled with its cable number and length, problems numbered where they are, and a
legend (#411, step 12).
