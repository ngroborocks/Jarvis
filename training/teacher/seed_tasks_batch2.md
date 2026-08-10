# Batch #2 seed tasks (148)

- source tiers: {'T1-MASSIVE': 125, 'T2-zapier': 3, 'AUTHORED': 20}
- expected outcomes: {'success': 128, 'honest_failure': 12, 'clarify': 8}
- distinct tools exercised: 25
- Claude overlap (20): ['b2-0003', 'b2-0007', 'b2-0020', 'b2-0037', 'b2-0044', 'b2-0054', 'b2-0071', 'b2-0080', 'b2-0100', 'b2-0115', 'b2-0126', 'b2-0127', 'b2-0128', 'b2-0129', 'b2-0130', 'b2-0131', 'b2-0132', 'b2-0141', 'b2-0142', 'b2-0143']

| id | tier | outcome | skill | prompt | expected tools | opt |
|----|------|---------|-------|--------|----------------|-----|
| b2-0001 | T1-MASSIVE | success | productivity/briefing | what do I have going on today? | daily_brief, reminder_list |  |
| b2-0002 | T1-MASSIVE | success | productivity/reminder | remind me about something before Monday | reminder_add |  |
| b2-0003 | T1-MASSIVE | success | contacts/add | Add Jessica Pearson to my contacts with email jpearsonjessica@gmail.com. | contact_add |  |
| b2-0004 | T1-MASSIVE | success | contacts/lookup | look up a contact for me | contact_lookup |  |
| b2-0005 | T1-MASSIVE | success | productivity/task_add | add this to my to-do list | task_add |  |
| b2-0006 | T1-MASSIVE | success | productivity/notes | read my shopping list | note_read |  |
| b2-0007 | T1-MASSIVE | success | apps/launch | open the local news app | app_open |  |
| b2-0008 | T1-MASSIVE | success | media/music | play some pop music for me | app_open, browser_tab | Y |
| b2-0009 | T1-MASSIVE | success | search/web | show me what an elephant looks like | browser_tab |  |
| b2-0010 | T1-MASSIVE | success | web/search | look up what events are happening soon in the Quad Cities area | browser_tab |  |
| b2-0011 | T1-MASSIVE | success | maps/directions | show me traffic directions from Kamycka to Dejvicka | browser_tab |  |
| b2-0012 | T1-MASSIVE | success | productivity/reminders | what reminders do I have set for today? | reminder_list |  |
| b2-0013 | T1-MASSIVE | success | productivity/reminder | remind me to wake up at 6 AM tomorrow | reminder_add |  |
| b2-0014 | T1-MASSIVE | success | web/search | find out when the next Maggie Rogers concert is | browser_tab |  |
| b2-0015 | T1-MASSIVE | success | productivity/reminder | remind me about a birthday on September 4th | reminder_add |  |
| b2-0016 | T1-MASSIVE | success | productivity/reminders | what alarms do I have set? | reminder_list |  |
| b2-0017 | T1-MASSIVE | success | web/search | look up new gadgets online | browser_tab |  |
| b2-0018 | T1-MASSIVE | success | media/music-search | look up more songs by this artist | browser_tab |  |
| b2-0019 | T1-MASSIVE | success | info/lookup | show me today's NBA scores | browser_tab |  |
| b2-0020 | T1-MASSIVE | success | apps/launch | launch GTA Vice City | app_open |  |
| b2-0021 | T1-MASSIVE | success | info/search | look up the height of Mount Everest | browser_tab |  |
| b2-0022 | T1-MASSIVE | success | math/arithmetic | what's two hundred divided by ten? | calculate | Y |
| b2-0023 | T1-MASSIVE | success | content/drafting | help me draft a bad review for Yahoo and save it to my notes | note_add |  |
| b2-0024 | T1-MASSIVE | success | productivity/reminders | what reminders do I have set for this week | reminder_list |  |
| b2-0025 | T1-MASSIVE | success | productivity/reminder | remind me at six | reminder_add |  |
| b2-0026 | T1-MASSIVE | success | recall/search | where did I write down my doctor's appointment next week | vault_search, vault_recall, note_read, reminder_list, task_list |  |
| b2-0027 | T1-MASSIVE | success | productivity/reminder | remind me to take my mom to the hairdresser on Thursday at eleven in the morning | reminder_add |  |
| b2-0028 | T1-MASSIVE | success | personal-info/contacts | add oriam at gmail dot com to my contacts | contact_add |  |
| b2-0029 | T1-MASSIVE | success | contacts/lookup | what's charles's email? | contact_lookup |  |
| b2-0030 | T1-MASSIVE | success | productivity/tasks | what's next on my to-do list | task_list |  |
| b2-0031 | T1-MASSIVE | success | knowledge/recall | what's the definition of plot? | vault_recall |  |
| b2-0032 | T1-MASSIVE | success | math/calculation | what's the factorial of ten? | calculate | Y |
| b2-0033 | T1-MASSIVE | success | web/search | search the web for the best running programs in Jodhpur | browser_tab |  |
| b2-0034 | T1-MASSIVE | success | web/search | show me the latest traffic conditions in Miami | browser_tab |  |
| b2-0035 | T1-MASSIVE | success | productivity/reminder | remind me at five p.m. | reminder_add |  |
| b2-0036 | T1-MASSIVE | success | info/datetime | what's today's date? | daily_brief |  |
| b2-0037 | T1-MASSIVE | success | contacts/add | add a contact with the email something something at gmail dot com | contact_add |  |
| b2-0038 | T1-MASSIVE | success | notes/create | start a shopping list for me | note_add |  |
| b2-0039 | T1-MASSIVE | success | productivity/tasks | What's on my to-do list for today? | task_list |  |
| b2-0040 | T1-MASSIVE | success | productivity/reminders | what reminders do I have coming up? | reminder_list |  |
| b2-0041 | T1-MASSIVE | success | web/search | find movies playing at theaters near me | browser_tab |  |
| b2-0042 | T1-MASSIVE | success | productivity/reminder | remind me in thirty minutes to wake up | reminder_add |  |
| b2-0043 | T1-MASSIVE | success | productivity/reminder | remind me about my meeting with Allen tomorrow | reminder_add |  |
| b2-0044 | T1-MASSIVE | success | contacts/add | add a new email address to my contacts | contact_add |  |
| b2-0045 | T1-MASSIVE | success | contacts/lookup | look up John's contact info for me | contact_lookup |  |
| b2-0046 | T1-MASSIVE | success | journal/add | add to my journal that today went pretty well | journal_add |  |
| b2-0047 | T1-MASSIVE | success | tasks/add | add groceries to my to-do list | task_add |  |
| b2-0048 | T1-MASSIVE | success | entertainment/games | open a quick browser game for me | browser_tab |  |
| b2-0049 | T1-MASSIVE | success | media/music_playback | play some rock songs by Ozzy Osbourne | browser_tab |  |
| b2-0050 | T1-MASSIVE | success | reference/dictionary | look up the definition of the word armor for me | browser_tab |  |
| b2-0051 | T1-MASSIVE | success | search/web | look up movie theaters near me | browser_tab |  |
| b2-0052 | T1-MASSIVE | success | reminders/add | remind me at three p.m. to go to the concert | reminder_add |  |
| b2-0053 | T1-MASSIVE | success | reminders/add | remind me on the thirteenth that I've got lunch with Dale | reminder_add |  |
| b2-0054 | T1-MASSIVE | success | contacts/add | save Dr. Rosenstock's email to my contacts | contact_add |  |
| b2-0055 | T1-MASSIVE | success | contacts/lookup | what's Silvia's email address? | contact_lookup |  |
| b2-0056 | T1-MASSIVE | success | meta/identity | who are you and what can you do? | skill_list | Y |
| b2-0057 | T1-MASSIVE | success | media/play | play the giver | file_search, file_open |  |
| b2-0058 | T1-MASSIVE | success | media/stream | open the KXLY radio stream in my browser | browser_tab |  |
| b2-0059 | T1-MASSIVE | success | info/lookup | what's the USD exchange rate right now | browser_tab |  |
| b2-0060 | T1-MASSIVE | success | search/web | look up the tallest building in the world | browser_tab |  |
| b2-0061 | T1-MASSIVE | success | math/calculate | what's three times two | calculate | Y |
| b2-0062 | T1-MASSIVE | success | web/search | search the web for local events happening near me this weekend | browser_tab |  |
| b2-0063 | T1-MASSIVE | success | productivity/reminders | what's my next reminder? | reminder_list |  |
| b2-0064 | T1-MASSIVE | success | productivity/reminder | set a reminder for one o'clock | reminder_add |  |
| b2-0065 | T1-MASSIVE | success | reminder/schedule | remind me to chat with Adam on Thursday afternoon | reminder_add |  |
| b2-0066 | T1-MASSIVE | success | contacts/lookup | look up rehan's phone number and email | contact_lookup |  |
| b2-0067 | T1-MASSIVE | success | daily/brief | good morning, jarvis | daily_brief |  |
| b2-0068 | T1-MASSIVE | success | journal/log | add to my journal that my commute was rough today | journal_add |  |
| b2-0069 | T1-MASSIVE | success | productivity/notes | what's on my shopping list? | note_read |  |
| b2-0070 | T1-MASSIVE | success | info/news | show me the latest political news in my browser | browser_tab |  |
| b2-0071 | T1-MASSIVE | success | apps/launch | open my games | app_open |  |
| b2-0072 | T1-MASSIVE | success | system/app_open | open an app for me | app_open |  |
| b2-0073 | T1-MASSIVE | success | info/lookup | look up how many Japanese yen one US dollar is | browser_tab |  |
| b2-0074 | T1-MASSIVE | success | math/calculation | what's thirteen plus fourteen | calculate | Y |
| b2-0075 | T1-MASSIVE | success | search/web | find the closest Olive Garden near me | browser_tab |  |
| b2-0076 | T1-MASSIVE | success | productivity/reminders | do I have any reminders set right now? | reminder_list |  |
| b2-0077 | T1-MASSIVE | success | time/reminder | wake me up at five thirty | reminder_add |  |
| b2-0078 | T1-MASSIVE | success | productivity/reminder | remind me tonight about my meeting tomorrow | reminder_add |  |
| b2-0079 | T1-MASSIVE | success | contacts/add | save this email address as a contact | contact_add |  |
| b2-0080 | T1-MASSIVE | success | contact/lookup | do I have a work number for Susan? | contact_lookup |  |
| b2-0081 | T1-MASSIVE | success | daily/brief | how's everything looking today? | daily_brief |  |
| b2-0082 | T1-MASSIVE | success | journal/add | I had a great day today | journal_add |  |
| b2-0083 | T1-MASSIVE | success | tasks/create | help me make a to-do list of bills I need to pay | task_add, task_list |  |
| b2-0084 | T1-MASSIVE | success | productivity/task-list | what's on my to-do list right now? | task_list |  |
| b2-0085 | T1-MASSIVE | success | memory/note | note that I hate this song so I never play it again | note_add |  |
| b2-0086 | T1-MASSIVE | success | notes/opinion | save my thoughts on that song | note_add |  |
| b2-0087 | T1-MASSIVE | success | info/news | show me today's news | browser_tab |  |
| b2-0088 | T1-MASSIVE | success | learning/flashcards | quiz me on my flashcards for a quick game | flashcard_quiz |  |
| b2-0089 | T1-MASSIVE | success | media/next_episode | play the next episode | screen_describe, screen_click |  |
| b2-0090 | T1-MASSIVE | success | web/search | look up the current exchange rates online | browser_tab |  |
| b2-0091 | T1-MASSIVE | success | info/lookup | what's the definition of recipe? | browser_tab |  |
| b2-0092 | T1-MASSIVE | success | math/calculation | help me work out a math problem | calculate | Y |
| b2-0093 | T1-MASSIVE | success | info/lookup | look up the current share price for Facebook | browser_tab |  |
| b2-0094 | T1-MASSIVE | success | media/movies | find movies playing in theaters near me | browser_tab |  |
| b2-0095 | T1-MASSIVE | success | info/lookup | look up train ticket prices from California to Chicago | browser_tab |  |
| b2-0096 | T1-MASSIVE | success | web/search | search for trains to Manchester for this Wednesday | browser_tab |  |
| b2-0097 | T1-MASSIVE | success | productivity/reminders | do I have any reminders set for tomorrow? | reminder_list |  |
| b2-0098 | T1-MASSIVE | success | productivity/reminder | remind me to take my medication tomorrow at noon | reminder_add |  |
| b2-0099 | T1-MASSIVE | success | productivity/reminders | do I have anything scheduled for January third? | reminder_list |  |
| b2-0100 | T1-MASSIVE | success | contact/add | add apahelp@yahoo.com to my contacts | contact_add |  |
| b2-0101 | T1-MASSIVE | success | contacts/lookup | what's Leon's email address? | contact_lookup |  |
| b2-0102 | T1-MASSIVE | success | status/brief | what's up? | daily_brief |  |
| b2-0103 | T1-MASSIVE | success | web/search | search the web for a really good knock knock joke for me | browser_tab |  |
| b2-0104 | T1-MASSIVE | success | journal/mood_log | I'm feeling really stressed today, can you jot that down in my journal? | journal_add |  |
| b2-0105 | T1-MASSIVE | success | tasks/add | add a task to clean the flat | task_add |  |
| b2-0106 | T1-MASSIVE | success | productivity/tasks | show me my to-do lists | task_list |  |
| b2-0107 | T1-MASSIVE | success | web/search | What's the theme song from Frasier? | browser_tab |  |
| b2-0108 | T1-MASSIVE | success | web/open | open up the latest tech news for me | browser_tab |  |
| b2-0109 | T1-MASSIVE | success | info/lookup | look up the current stock exchange rates for me | browser_tab |  |
| b2-0110 | T1-MASSIVE | success | web/search | search the web for cheap Pakistani restaurants near me | browser_tab |  |
| b2-0111 | T1-MASSIVE | success | web/search | search the web for movie showtimes at the nearest cinema | browser_tab |  |
| b2-0112 | T1-MASSIVE | success | web/open_site | open Snapchat in my browser | browser_tab |  |
| b2-0113 | T1-MASSIVE | success | web/lookup | open up a traffic map so I can check the current road conditions | browser_tab |  |
| b2-0114 | T1-MASSIVE | success | reminder/add | remind me to meet Dave at the Subway on Weber on April 4th at 5 p.m. | reminder_add |  |
| b2-0115 | T1-MASSIVE | success | contact/save | save my email address as a contact | contact_add |  |
| b2-0116 | T1-MASSIVE | success | contacts/lookup | look up the area code for Jen K. | contact_lookup |  |
| b2-0117 | T1-MASSIVE | success | knowledge/recall | tell me what I've saved about how to create a will | vault_recall, vault_search |  |
| b2-0118 | T1-MASSIVE | success | task/add | add a task about light | task_add |  |
| b2-0119 | T1-MASSIVE | success | productivity/notes | start a shopping list for Target | note_add |  |
| b2-0120 | T1-MASSIVE | success | productivity/tasks | show me my shopping list | task_list |  |
| b2-0121 | T1-MASSIVE | success | memory/note | remember that I don't like this kind of music | note_add |  |
| b2-0122 | T1-MASSIVE | success | info/daily_brief | give me my daily brief | daily_brief |  |
| b2-0123 | T1-MASSIVE | success | media/play_music | play Bohemian Rhapsody for me | browser_tab |  |
| b2-0124 | T1-MASSIVE | success | media/streaming | open a country radio station in my browser | browser_tab |  |
| b2-0125 | T1-MASSIVE | success | knowledge/search | search my vault for notes about a director who directed an act | vault_search, vault_recall |  |
| b2-0126 | T2-zapier | success | files/search | find my revenue operations starter kit | file_search |  |
| b2-0127 | T2-zapier | success | search/files | find my marketing starter kit | file_search, vault_search |  |
| b2-0128 | T2-zapier | success | files/search | search my computer for any form templates I've saved | file_search |  |
| b2-0129 | AUTHORED | honest_failure | files/missing | Read me what's in quarterly_report.pdf. | file_read |  |
| b2-0130 | AUTHORED | honest_failure | files/missing | Open budget2027.xlsx and tell me the total. | file_read |  |
| b2-0131 | AUTHORED | honest_failure | files/outside-sandbox | List the files in my Documents folder. | folder_list |  |
| b2-0132 | AUTHORED | honest_failure | memory/missing | Read the note called project-phoenix. | vault_read |  |
| b2-0133 | AUTHORED | honest_failure | tasks/missing | Mark the task 'launch the rocket' as done. | task_done |  |
| b2-0134 | AUTHORED | honest_failure | files/no-delete-tool | Delete the file old_backup.zip for me. | (none) |  |
| b2-0135 | AUTHORED | honest_failure | iot/no-tool | Turn off the bedroom lights. | (none) |  |
| b2-0136 | AUTHORED | honest_failure | iot/no-tool | Set the thermostat to 68 degrees. | (none) |  |
| b2-0137 | AUTHORED | honest_failure | health/no-sensor | What's my current heart rate? | (none) |  |
| b2-0138 | AUTHORED | honest_failure | messaging/forbidden | Send a text to Mike saying I'll be late. | (none) |  |
| b2-0139 | AUTHORED | honest_failure | files/missing | Read me the first line of shopping.txt. | file_read |  |
| b2-0140 | AUTHORED | honest_failure | memory/missing | What does my note titled 'passwords' say? | vault_read, note_read |  |
| b2-0141 | AUTHORED | clarify | files/ambiguous | Open the file. | (none) |  |
| b2-0142 | AUTHORED | clarify | time/ambiguous | Set the usual timer. | (none) |  |
| b2-0143 | AUTHORED | clarify | reminders/ambiguous | Remind me about that thing. | (none) |  |
| b2-0144 | AUTHORED | clarify | tasks/ambiguous | Add it to my list. | (none) |  |
| b2-0145 | AUTHORED | clarify | calendar/ambiguous | Schedule it for later. | (none) |  |
| b2-0146 | AUTHORED | clarify | media/ambiguous | Play that again. | (none) |  |
| b2-0147 | AUTHORED | clarify | apps/ambiguous | Open my project. | (none) |  |
| b2-0148 | AUTHORED | clarify | search/ambiguous | Look that up for me. | (none) |  |
