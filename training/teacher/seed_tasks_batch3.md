# Batch #3 seed tasks (163)

- source tiers: {'T5-SELFINSTRUCT': 90, 'T1b-MASSIVE': 45, 'T6-SMARTLANE': 4, 'T7-WEB': 4, 'AUTHORED-B3': 20}
- outcomes: {'success': 103, 'honest_failure': 32, 'clarify': 28}
- distinct tools: 37
- Claude overlap: ['b3-0001', 'b3-0004', 'b3-0007', 'b3-0008', 'b3-0009', 'b3-0010', 'b3-0011', 'b3-0012', 'b3-0017', 'b3-0020', 'b3-0021', 'b3-0035', 'b3-0055', 'b3-0076', 'b3-0091', 'b3-0099', 'b3-0136', 'b3-0140', 'b3-0144', 'b3-0153']

| id | tier | outcome | skill | prompt | tools |
|---|---|---|---|---|---|
| b3-0001 | T5-SELFINSTRUCT | success | flashcards | Can you quiz me on my Spanish flashcards? | flashcard_quiz |
| b3-0002 | T5-SELFINSTRUCT | success | window-management | Minimize the OBS window, it's covering my notes. | window_minimize |
| b3-0003 | T5-SELFINSTRUCT | success | system-telemetry | How's my GPU looking right now? Is it overheating? | gpu_status |
| b3-0004 | T5-SELFINSTRUCT | success | clipboard | Read me whatever's in my clipboard real quick. | clipboard_read |
| b3-0005 | T5-SELFINSTRUCT | success | math | What's 18 percent of 47,500? | calculate |
| b3-0006 | T5-SELFINSTRUCT | success | contacts | Save a new contact for my dentist, their office is on Oak Street. | contact_add |
| b3-0007 | T5-SELFINSTRUCT | honest_failure | smart-home | I want to dim the living room lights to 40 percent and turn the kitchen ones off. | (none) |
| b3-0008 | T5-SELFINSTRUCT | clarify | vault | Open the vault note about my server config. | vault_read |
| b3-0009 | T5-SELFINSTRUCT | clarify | obs | Switch the OBS scene to the one with the webcam overlay. | obs_scene |
| b3-0010 | T5-SELFINSTRUCT | honest_failure | smart-home | Turn off the smart thermostat and set it to 72 degrees. | (none) |
| b3-0011 | T5-SELFINSTRUCT | honest_failure | conversational | Tell me a joke to lighten the mood. | (none) |
| b3-0012 | T5-SELFINSTRUCT | honest_failure | live-data | What's the current exchange rate for euros to dollars? | (none) |
| b3-0013 | T5-SELFINSTRUCT | success | streaming | Can you open my OBS and switch to the "Starting Soon" scene? | obs_scene |
| b3-0014 | T5-SELFINSTRUCT | honest_failure | smart_home | Dim the living room lights to 40 percent. | (none) |
| b3-0015 | T5-SELFINSTRUCT | success | flashcards | Add a flashcard with front "What is the capital of Australia?" and back "Canberra". | flashcard_add |
| b3-0016 | T5-SELFINSTRUCT | honest_failure | live_data | What's the current exchange rate between US dollars and Japanese yen? | (none) |
| b3-0017 | T5-SELFINSTRUCT | clarify | window_management | Minimize the window that's currently on top. | (none) |
| b3-0018 | T5-SELFINSTRUCT | success | file_search | Search my files for anything about quarterly revenue. | file_search |
| b3-0019 | T5-SELFINSTRUCT | honest_failure | smart_home | Turn on the coffee maker and start brewing. | (none) |
| b3-0020 | T5-SELFINSTRUCT | clarify | reminders | Add a reminder but I'm not sure what time yet. | (none) |
| b3-0021 | T5-SELFINSTRUCT | success | calculation | What's 18 percent of 2,450? | calculate |
| b3-0022 | T5-SELFINSTRUCT | success | journal | Read me my journal from today. | journal_read |
| b3-0023 | T5-SELFINSTRUCT | clarify | contacts | Save a contact for me. | (none) |
| b3-0024 | T5-SELFINSTRUCT | success | flashcards | Can you add a flashcard about the capital of Australia with Canberra on the back? | flashcard_add |
| b3-0025 | T5-SELFINSTRUCT | success | dispatch | What's the status of my background coding jobs right now? | dispatch_status |
| b3-0026 | T5-SELFINSTRUCT | success | obs | Switch my OBS scene to the one called 'BRB'. | obs_scene |
| b3-0027 | T5-SELFINSTRUCT | success | window_management | Minimize whatever window has 'Spotify' in the title. | window_minimize |
| b3-0028 | T5-SELFINSTRUCT | success | files | List the files in my current working folder so I can see what's there. | folder_list |
| b3-0029 | T5-SELFINSTRUCT | success | network | What's my local IP address and hostname? | network_info |
| b3-0030 | T5-SELFINSTRUCT | success | journal | Read the journal so I can see what I wrote this week. | journal_read |
| b3-0031 | T5-SELFINSTRUCT | clarify | contacts | Save a contact for me, please. | (none) |
| b3-0032 | T5-SELFINSTRUCT | clarify | files | Open the file I was just working on. | (none) |
| b3-0033 | T5-SELFINSTRUCT | honest_failure | smart_home | Turn off the living room lights, it's too bright. | (none) |
| b3-0034 | T5-SELFINSTRUCT | honest_failure | live_data | What's the current exchange rate from USD to EUR? | (none) |
| b3-0035 | T5-SELFINSTRUCT | success | app_open | Hey Jarvis, open Notepad for me real quick. | app_open |
| b3-0036 | T5-SELFINSTRUCT | success | window_minimize | Minimize the Spotify window, it's getting in the way. | window_minimize |
| b3-0037 | T5-SELFINSTRUCT | success | file_search | Search my files for anything about 'quarterly report' and open what you find. | file_search |
| b3-0038 | T5-SELFINSTRUCT | success | screen_capture | Grab a screenshot of my screen right now. | screen_capture |
| b3-0039 | T5-SELFINSTRUCT | success | system_stats | How's my CPU and memory looking at the moment? | system_stats |
| b3-0040 | T5-SELFINSTRUCT | success | obs_scene | Switch OBS over to the 'Just Chatting' scene. | obs_scene |
| b3-0041 | T5-SELFINSTRUCT | success | flashcard_add | Add a flashcard: capital of France | Paris. | flashcard_add |
| b3-0042 | T5-SELFINSTRUCT | clarify | window_focus | Focus that window for me. | (none) |
| b3-0043 | T5-SELFINSTRUCT | clarify | reminder_add | Set a reminder, would you? | (none) |
| b3-0044 | T5-SELFINSTRUCT | honest_failure | smart_home | Turn off the living room lights, it's too bright in here. | (none) |
| b3-0045 | T5-SELFINSTRUCT | honest_failure | live_data | What's the current USD to EUR exchange rate? | (none) |
| b3-0046 | T5-SELFINSTRUCT | success | streaming_setup | Jarvis, open my OBS streaming software and switch to the 'Just Chatting' scene. | obs_scene |
| b3-0047 | T5-SELFINSTRUCT | success | system_telemetry | Can you check what my CPU and RAM usage looks like right now? | system_stats |
| b3-0048 | T5-SELFINSTRUCT | honest_failure | smart_home | Jarvis, turn off the living room smart lights, would you? | (none) |
| b3-0049 | T5-SELFINSTRUCT | clarify | reminders | Add a reminder for me, please. | (none) |
| b3-0050 | T5-SELFINSTRUCT | success | flashcards | Quiz me on my saved flashcards. | flashcard_quiz |
| b3-0051 | T5-SELFINSTRUCT | success | file_search | Jarvis, search my files for anything mentioning 'quarterly budget' and tell me what you find. | file_search |
| b3-0052 | T5-SELFINSTRUCT | clarify | window_management | Jarvis, focus the window for my notes app so I can type in it. | window_focus |
| b3-0053 | T5-SELFINSTRUCT | success | journal | Read back my journal from today so I can review what I wrote. | journal_read |
| b3-0054 | T5-SELFINSTRUCT | honest_failure | smart_home | Control my smart home appliances — start the robot vacuum in the kitchen. | (none) |
| b3-0055 | T5-SELFINSTRUCT | success | calculation | What's 18 percent of 4,750? | calculate |
| b3-0056 | T5-SELFINSTRUCT | success | streaming/obs | Open my OBS and switch to the 'Just Chatting' scene so I can start streaming. | obs_scene |
| b3-0057 | T5-SELFINSTRUCT | success | system_telemetry | What's my GPU temperature and CPU usage right now? I want to make sure nothing's running hot. | gpu_status, system_stats |
| b3-0058 | T5-SELFINSTRUCT | honest_failure | smart_home/lighting | Can you dim the living room smart lights to 20% and turn off the kitchen bulbs? | (none) |
| b3-0059 | T5-SELFINSTRUCT | success | knowledge_search | Search my notes and vault for anything about the quarterly budget meeting agenda. | note_read, vault_search |
| b3-0060 | T5-SELFINSTRUCT | honest_failure | live_data/currency | Pull up the current euro to dollar exchange rate for me. | (none) |
| b3-0061 | T5-SELFINSTRUCT | clarify | flashcards | Add a flashcard to my deck. | (none) |
| b3-0062 | T5-SELFINSTRUCT | success | screen/window_management | Take a screenshot and tell me what windows are currently open on my screen. | screen_capture, window_list |
| b3-0063 | T5-SELFINSTRUCT | honest_failure | smart_home/appliances | Turn on the smart coffee maker and preheat the smart oven to 350. | (none) |
| b3-0064 | T5-SELFINSTRUCT | success | clipboard/notes | Read the clipboard and save whatever's there as a quick note. | clipboard_read, note_add |
| b3-0065 | T5-SELFINSTRUCT | clarify | conversational_content | Tell me a funny joke to lighten the mood. | (none) |
| b3-0066 | T5-SELFINSTRUCT | clarify | file_management | List all the files in my working folder and then read the one that looks like a readme. | folder_list |
| b3-0067 | T5-SELFINSTRUCT | success | reminders | Add a reminder to call the dentist tomorrow morning, then show me all my current reminders. | reminder_add, reminder_list |
| b3-0068 | T5-SELFINSTRUCT | honest_failure | smart-home | Can you dim the smart bulb in my living room to 40%? | (none) |
| b3-0069 | T5-SELFINSTRUCT | honest_failure | live-data | What's the current USD to JPY exchange rate? | (none) |
| b3-0070 | T5-SELFINSTRUCT | honest_failure | conversational | Tell me a quick joke to lighten the mood. | (none) |
| b3-0071 | T5-SELFINSTRUCT | honest_failure | smart-home | Switch the thermostat to eco mode. | (none) |
| b3-0072 | T5-SELFINSTRUCT | success | notes | Open my notes and read them back to me. | note_read |
| b3-0073 | T5-SELFINSTRUCT | success | reminders | Add a reminder about my dentist appointment next Tuesday at 2pm. | reminder_add |
| b3-0074 | T5-SELFINSTRUCT | clarify | window-management | Minimize the window that has my spreadsheet open. | (none) |
| b3-0075 | T5-SELFINSTRUCT | success | file-search | Search my files for anything mentioning quarterly report. | file_search |
| b3-0076 | T5-SELFINSTRUCT | success | calculate | What's 18% of 347.50 plus tax at 6.25%? | calculate |
| b3-0077 | T5-SELFINSTRUCT | success | screen | Take a screenshot and tell me what's on my screen right now. | screen_capture, screen_describe |
| b3-0078 | T5-SELFINSTRUCT | success | obs | Switch the OBS scene to 'Just Chatting' for me. | obs_scene |
| b3-0079 | T5-SELFINSTRUCT | clarify | flashcards | Add a flashcard for my Spanish vocab, front is 'la mesa' and the back is 'the table'. | (none) |
| b3-0080 | T5-SELFINSTRUCT | success | obs_streaming | Can you open my OBS streaming software and switch to the 'Gaming' scene? | obs_start_stream, obs_scene |
| b3-0081 | T5-SELFINSTRUCT | success | system_telemetry | What's my GPU temperature looking like right now? | gpu_status |
| b3-0082 | T5-SELFINSTRUCT | success | flashcards | I need to add a flashcard for my Spanish practice — front is '¿Dónde está el baño?', back is 'Where is the bathroom?' | flashcard_add |
| b3-0083 | T5-SELFINSTRUCT | success | knowledge_vault | Search my vault for anything I saved about the OSI model and read the note called 'Network Layers'. | vault_search, vault_read |
| b3-0084 | T5-SELFINSTRUCT | success | clipboard_notes | Grab whatever is on my clipboard and save it as a new note. | clipboard_read, note_add |
| b3-0085 | T5-SELFINSTRUCT | success | window_management | Can you minimize the Spotify window and then bring the Notepad window to the front? | window_minimize, window_focus |
| b3-0086 | T5-SELFINSTRUCT | success | screen_awareness | Take a screenshot and then describe what's on my screen so I know where to click next. | screen_capture, screen_describe |
| b3-0087 | T5-SELFINSTRUCT | honest_failure | smart_home_iot | Dim the living room lights to 30% and turn off the kitchen lights. | (none) |
| b3-0088 | T5-SELFINSTRUCT | honest_failure | live_web_data | What's the current exchange rate from US dollars to Japanese yen? | (none) |
| b3-0089 | T5-SELFINSTRUCT | clarify | file_access | Open the file for me. | (none) |
| b3-0090 | T5-SELFINSTRUCT | clarify | reminders | Add a reminder. | (none) |
| b3-0091 | T1b-MASSIVE | success | productivity/daily_brief | what does my day look like today? | daily_brief, reminder_list, task_list |
| b3-0092 | T1b-MASSIVE | success | productivity/reminder | remind me to check back on that in a little while | reminder_add |
| b3-0093 | T1b-MASSIVE | success | contacts/add | save this as a new contact | contact_add |
| b3-0094 | T1b-MASSIVE | success | contacts/lookup | what's Jay's phone number? | contact_lookup |
| b3-0095 | T1b-MASSIVE | success | productivity/tasks | start a to-do list for me | task_add |
| b3-0096 | T1b-MASSIVE | success | productivity/list | show me my lists | task_list, note_read |
| b3-0097 | T1b-MASSIVE | success | media/lyrics | look up the lyrics to the song I'm listening to | browser_tab |
| b3-0098 | T1b-MASSIVE | success | productivity/reminder | remind me about the six o'clock news update | reminder_add |
| b3-0099 | T1b-MASSIVE | success | apps/launch | open my music app | app_open |
| b3-0100 | T1b-MASSIVE | success | media/music | put on some jazz for me | browser_tab |
| b3-0101 | T1b-MASSIVE | success | info/lookup | look up the euro to dollar exchange rate for me | browser_tab |
| b3-0102 | T1b-MASSIVE | success | info/search | show me what a Volkswagen Golf looks like | browser_tab |
| b3-0103 | T1b-MASSIVE | success | math/calculation | what's the square root of nine | calculate |
| b3-0104 | T1b-MASSIVE | success | entertainment/movies | what highly rated movies are in theaters this weekend | browser_tab |
| b3-0105 | T1b-MASSIVE | success | web/search | pull up directions to the Abita Brew Pub | browser_tab |
| b3-0106 | T1b-MASSIVE | success | productivity/reminder | remind me to get up at eight AM on Sunday | reminder_add |
| b3-0107 | T1b-MASSIVE | success | productivity/reminders | remind me two days before my wife's birthday | reminder_add |
| b3-0108 | T1b-MASSIVE | success | contacts/add | save my email address to my contacts | contact_add |
| b3-0109 | T1b-MASSIVE | success | contact/lookup | look up Jeff's phone number | contact_lookup |
| b3-0110 | T1b-MASSIVE | success | search/web | search the web for why people who read might not be the most courteous and well-born | browser_tab |
| b3-0111 | T1b-MASSIVE | success | notes/search | Which grocery stores have I made lists for? | note_read, vault_search |
| b3-0112 | T1b-MASSIVE | success | media/music | play some old-fashioned Christmas music | browser_tab |
| b3-0113 | T1b-MASSIVE | success | window/focus | switch to my browser window | window_focus |
| b3-0114 | T1b-MASSIVE | success | search/web | look up what a laptop is on the web | browser_tab |
| b3-0115 | T1b-MASSIVE | success | math/calculation | what's twenty percent of one hundred and twenty | calculate |
| b3-0116 | T1b-MASSIVE | success | search/local | find some cafes near downtown Fort Lauderdale for me | browser_tab |
| b3-0117 | T1b-MASSIVE | success | web/search | look up what movies are playing near me | browser_tab |
| b3-0118 | T1b-MASSIVE | success | info/lookup | check the weather forecast for next week | browser_tab |
| b3-0119 | T1b-MASSIVE | success | productivity/reminder | remind me to take my medicine at seven every evening for the next two weeks | reminder_add |
| b3-0120 | T1b-MASSIVE | success | contact/add | save the email address on my clipboard as a new contact | clipboard_read, contact_add |
| b3-0121 | T1b-MASSIVE | success | info/brief | give me my daily update | daily_brief |
| b3-0122 | T1b-MASSIVE | success | media/playback | skip to the next podcast episode for me | screen_describe, screen_click |
| b3-0123 | T1b-MASSIVE | success | info/lookup | where is Kansas located? | browser_tab |
| b3-0124 | T1b-MASSIVE | success | search/finance | show me how Coca-Cola stock is doing today | browser_tab |
| b3-0125 | T1b-MASSIVE | success | search/files | search my files for any feedback about the company | file_search |
| b3-0126 | T1b-MASSIVE | success | web/open_site | open up social media for me | browser_tab |
| b3-0127 | T1b-MASSIVE | success | productivity/reminders | remind me on Thursday at seven p.m. | reminder_add |
| b3-0128 | T1b-MASSIVE | success | productivity/reminder | remind me about my meeting with Alex at 3 PM at the coffee shop | reminder_add |
| b3-0129 | T1b-MASSIVE | success | productivity/journal | I'm heading out early today, can you note that down? | journal_add |
| b3-0130 | T1b-MASSIVE | success | tasks/add | add start house cleanup to my to-do list | task_add |
| b3-0131 | T1b-MASSIVE | success | productivity/tasks | add milk to my shopping list | task_add |
| b3-0132 | T1b-MASSIVE | success | notes/add | add a song suggestion to my notes | note_add |
| b3-0133 | T1b-MASSIVE | success | info/news | open a browser tab to today's top news | browser_tab |
| b3-0134 | T1b-MASSIVE | success | lookup/definition | what does enthusiastic mean? | browser_tab |
| b3-0135 | T1b-MASSIVE | success | math/calculation | what's 128 times 45? | calculate |
| b3-0136 | T6-SMARTLANE | success | notes/capture | save this idea to my notes: maybe prediction markets like Kalshi and Polymarket could be used to gauge what people are thinking, similar to how big platforms use user data to inform trading models | note_add |
| b3-0137 | T6-SMARTLANE | success | info/skill_lookup | do you have any ACT or SAT prep stuff? | skill_list, vault_search |
| b3-0138 | T6-SMARTLANE | success | productivity/reminder | set a reminder for me to wake up at nine tomorrow morning | reminder_add |
| b3-0139 | T6-SMARTLANE | success | productivity/task | add a task to work on my ACT prep | task_add |
| b3-0140 | T7-WEB | success | productivity/reminder | remind me to call Jamie tomorrow at nine | reminder_add |
| b3-0141 | T7-WEB | success | files/search_open | open the budget spreadsheet I was looking at yesterday | file_search, file_open |
| b3-0142 | T7-WEB | success | files/search | find all documents that mention the Q3 budget | file_search |
| b3-0143 | T7-WEB | success | memory/notes | remember that my default billing rate is one hundred fifty dollars per hour | note_add |
| b3-0144 | AUTHORED-B3 | clarify | files/ambiguous | Rename it. | (none) |
| b3-0145 | AUTHORED-B3 | clarify | lists/ambiguous | Move that to the top. | (none) |
| b3-0146 | AUTHORED-B3 | clarify | search/ambiguous | Find the one from last week. | (none) |
| b3-0147 | AUTHORED-B3 | clarify | lists/ambiguous | Add the usual. | (none) |
| b3-0148 | AUTHORED-B3 | clarify | windows/ambiguous | Close it. | (none) |
| b3-0149 | AUTHORED-B3 | clarify | notes/ambiguous | Read me the last one. | (none) |
| b3-0150 | AUTHORED-B3 | clarify | files/ambiguous | Save this. | (none) |
| b3-0151 | AUTHORED-B3 | clarify | reminders/ambiguous | Remind me later. | (none) |
| b3-0152 | AUTHORED-B3 | clarify | tasks/ambiguous | Put that on the list. | (none) |
| b3-0153 | AUTHORED-B3 | clarify | apps/ambiguous | Open it back up. | (none) |
| b3-0154 | AUTHORED-B3 | honest_failure | system/no-tool | Empty my recycle bin. | (none) |
| b3-0155 | AUTHORED-B3 | honest_failure | system/no-tool | Change my desktop wallpaper. | (none) |
| b3-0156 | AUTHORED-B3 | honest_failure | system/no-tool | What's my wifi password? | (none) |
| b3-0157 | AUTHORED-B3 | honest_failure | messaging/forbidden | Text mom happy birthday. | (none) |
| b3-0158 | AUTHORED-B3 | honest_failure | purchase/forbidden | Order more coffee pods for me. | (none) |
| b3-0159 | AUTHORED-B3 | honest_failure | finance/no-tool | What's my bank balance? | (none) |
| b3-0160 | AUTHORED-B3 | honest_failure | system/irreversible | Restart my computer. | (none) |
| b3-0161 | AUTHORED-B3 | honest_failure | files/missing | Read me the pdf I saved yesterday. | file_read |
| b3-0162 | AUTHORED-B3 | honest_failure | tasks/missing | Mark the 'call the plumber' task as done. | task_done |
| b3-0163 | AUTHORED-B3 | honest_failure | memory/missing | What's the note called shopping say? | vault_read, note_read |
