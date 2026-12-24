# What we haven't solved

- **We can't prove someone's mother tongue.** Listeners say the clip was in Eggon, and gold rounds check that they understand it. Neither proves they grew up with it.
- **Friends can cheat together.** In our simulation, a speaker with a secret code whose friends are half of the listeners earns 15% of honest pay. At 30% friends it's 3 to 8%.
- **The simulation rests on guesses,** mainly that an honest listener is right 90% of the time. The 20-clip test will give us a real number.
- **Six pictures vary in two ways, not five.** Someone who catches a single word can guess right up to half the time. The panel of listeners is what guards against that.
- **AI could be used to speak or listen.** A good enough text-to-speech voice or speech model could pass as a person. As AI improves on a language, its pay falls.
- **A replayed recording can slip past the copy check.** At 7 seconds it caught every copy we made, including trimmed and noisy ones. At 5 seconds some noisy copies get through, and a heavily trimmed one isn't compared at all. New pictures every round are the main defence.
- **The first known-answer clips need trust.** They come from someone who records beside the owner. If that person is careless, honest listeners look wrong.
- **The Hausa screens are an unchecked draft.** They stay off until a Hausa speaker approves them. There are no Eggon screens. Eggon speakers get English, Hausa once it's checked, or instructions read aloud.
- **One person can hold many accounts.** Invite links slow this down. They don't stop it.
- **Dishonest validators.** Every epoch's votes, scores and weights go into a record, and `make verify` redoes the sums. That catches bad arithmetic and changed files. It can't catch a validator that invents votes, leaves out a run, or cuts the end off one. We run the only validator for now.
- **Recordings travel unencrypted between station and validator.** Requests are signed, so they can't be changed or replayed, but someone on the network path could listen. Until that's fixed, both run on one machine, or no real voices cross a public network.
- **Second panels need ten trusted listeners** for a language. With fewer, no second panel is drawn, so that check on cheats is off.
- **A debt can be dodged with a new hotkey.** Points owed after a failed second panel stay with the old one.
- **The record names hotkeys,** so someone's votes can be linked to each other. Before a record from real people is published, the consent text has to say so. It doesn't yet.
- **Picture descriptions are narrow.** Animals, tools, counts, colours and positions aren't a whole language.
- **Dialects.** Eggon has many. A failed clip may be a dialect gap, not a bad recording.
- **Published hashes and chain weights can't be erased** when someone withdraws. Our copies of the voice can.
