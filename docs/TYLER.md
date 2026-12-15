# Tyler's setup guide (iPhone)

Do this once. It takes about 30 minutes, all on your iPhone. After that you never open any of this again: you shoot on your glasses and say "post it".

**You will end up with:** your glasses reading you a ready-made caption for your best clips, and posting them to Instagram when you say yes.

## Before you start

Have these ready. Tap a link if you are missing one.

| You need | Link |
|---|---|
| Your glasses paired to the Meta AI app | [Meta AI on the App Store](https://apps.apple.com/us/app/meta-ai/id1558240027) |
| WhatsApp on your iPhone | [WhatsApp on the App Store](https://apps.apple.com/us/app/whatsapp-messenger/id310633997) |
| The Shortcuts app (it comes with iPhone; reinstall it if you deleted it) | [Shortcuts on the App Store](https://apps.apple.com/us/app/shortcuts/id915249334) |
| A credit or debit card for hosting, about $7 to $10 a month | |
| **The deploy link** from Luke | Luke texts you this |

One word you will see: your **server**. It is a small private computer in the cloud that does the editing for you. You rent it, so it is yours.

---

## Part 1. Get your server (5 minutes)

1. Tap **the deploy link** Luke sent you. It opens a site called Render.
2. Make a Render account. Signing up with Google or email is fine. ([render.com](https://render.com) if you want to look first.)
3. Add your card when it asks.
4. You will see a page that says **povpilot**. Do not type anything. Tap **Deploy Blueprint** (the button may say **Apply**).
5. Wait until it says **Live**. This takes 3 to 6 minutes. You can leave the page open.
6. Tap the address that ends in `.onrender.com`. This is your server.
7. Tap the blue **Make it mine** button. **Do this right away.** Whoever taps it first owns the server.

✅ **You are done with this part when** you see a page that says "Hey Tyler."

**Now do two things on that page:**

- Add it to your Home Screen so you can find it again: tap the **Share** button in Safari, then **Add to Home Screen**.
- Under **One thing first**, tap **Copy link** and send that link to Luke in a private text. It is like a house key. Do not post it anywhere.

⏸ **Stop here until Luke says "keys are in."** He also sends you an Instagram tester invite, which you need for Part 2.

---

## Part 2. Connect Instagram (5 minutes)

Your Instagram has to be a Creator account. It is free and you keep all your posts and followers.

1. Open Instagram. Go to your profile, tap the **menu** (three lines, top right), then **Account type and tools**, then **Switch to professional account**. Pick **Creator**. ([Instagram's own instructions](https://help.instagram.com/502981923235522))
2. Accept Luke's invite. In Instagram go to the **menu**, **Website permissions**, **Apps and websites**, **Tester invites**, and tap **Accept**. If you cannot find it in the app, open [instagram.com/accounts/manage_access](https://www.instagram.com/accounts/manage_access/) in Safari.
3. Go back to your setup page (the Home Screen icon). Tap **Connect Instagram**.
4. Log in on Instagram's page and tap **Allow**.

✅ **Done when** step 1 on your setup page shows a green tick and "Connected as @yourname".

Want posts on Threads too? Tap **Connect Threads** and do the same. You can skip it.

---

## Part 3. Send your glasses captures to your server (10 minutes)

First, make sure your glasses save to your phone:

1. Open the **Meta AI** app. Tap **Glasses** (top right), **Device settings**, **Media**.
2. Make sure **Auto-import media** is on. ([Meta's instructions](https://www.meta.com/help/ai-glasses/1510723473009423/))

Now the Shortcut. If your setup page shows a blue **Install the Shortcut** button, tap it, paste your upload link when it asks, and skip to "Make it run by itself". If not, build it:

1. On your setup page, in step 3, tap **Copy link**.
2. Open the **Shortcuts** app. Tap **+** (top right).
3. Tap the name at the top, choose **Rename**, and call it **Send glasses captures**.
4. Tap **Search Actions**, type **Find Photos**, and tap it.
5. Tap **Add Filter**. Change it to say **Album** is **Meta AI**. (If you do not see an album called Meta AI, look for **Meta View**. It is the album your glasses photos land in.)
6. Tap **Add Filter** again. Change it to **Date Added** is **in the last** **2** **days**.
7. Search for **Repeat with Each** and tap it.
8. Search for **Get Contents of URL** and tap it. Drag it so it sits **between** "Repeat with Each" and "End Repeat".
9. Tap the word **URL** and paste your link.
10. Tap the small arrow **>** next to it. Set **Method** to **POST**. Set **Request Body** to **Form**.
11. Tap **Add new field**, choose **File**. Type **file** as the key. For the value, choose **Repeat Item**.
12. Tap **Done**.

**Make it run by itself:**

1. In Shortcuts, tap **Automation** at the bottom, then **+**.
2. Tap **App**. Choose **Meta AI**. Tick **Is Closed** only. Choose **Run Immediately**. Tap **Next**.
3. Pick **Send glasses captures**.
4. Do it once more: **+**, **Charger**, **Is Connected**, **Run Immediately**, **Next**, pick **Send glasses captures**.

([Apple's guide to automations](https://support.apple.com/guide/shortcuts/create-a-new-personal-automation-apdfbdbd7123/ios))

**Test it:**

1. Take a photo with your glasses.
2. Put the glasses in their case for a minute so the photo moves to your phone.
3. Open the Meta AI app, then close it.
4. The first time, iPhone asks whether the Shortcut may use your photos and send them to your server. Tap **Always Allow**.

✅ **Done when** step 3 on your setup page says "1 capture received so far". Refresh the page to check.

---

## Part 4. Pair WhatsApp so you can do it by voice (5 minutes)

Your glasses read WhatsApp messages out loud. Your editor messages you a draft, and you answer by talking.

1. On your setup page, tap **Open WhatsApp and pair**. WhatsApp opens with a message already typed.
2. Tap **Send**. You get a reply saying you are paired.
3. Tap the number at the top of that chat, tap **Add to contacts** (or **Create New Contact**), and name it **Pilot**.
4. Connect WhatsApp to your glasses. In the **Meta AI** app: **Glasses** (top right), **Device settings**, **Communication**, then **Connect** next to WhatsApp. ([Meta's instructions](https://www.meta.com/help/ai-glasses/647079267216457/))
5. Turn on message announcements so the glasses read new messages to you. ([Meta's instructions show where](https://www.meta.com/help/ai-glasses/493802475697609/))

**Test it.** Put your glasses on and say: **"Hey Meta, message Pilot on WhatsApp."** When it asks what to say, say **"what's pending"**. Say **"yes"** to send. You should hear an answer within a few seconds.

✅ **Done when** step 4 on your setup page shows a green tick.

---

## Part 5. Teach it to sound like you (3 minutes)

On your setup page, step 5:

1. Write a line or two about you and your account.
2. Paste 5 to 10 captions you have written that sound like you, one per line.
3. Tap **Save**.

This is the difference between captions that sound like you and captions that sound like an ad.

---

## Part 6. Go live

You start in **practice mode**. Everything works except the final post, so you can try it safely. Shoot a few things, listen to the drafts, say "post it", and check your queue page to see what would have gone out.

When you are happy, text Luke: **"turn on live."**

---

## How you use it every day

1. Shoot on your glasses like normal.
2. Put them in the case now and then. That is when clips move to your phone.
3. When a clip is good, your glasses say something like: *"Draft 12. Sunset from the ridge. Caption: earned this one."*
4. Answer by voice. Say **"Hey Meta, message Pilot on WhatsApp"**, then one of these:

| Say | What happens |
|---|---|
| **"post it"** | It goes to Instagram. |
| **"make it funnier"** (or shorter, or anything) | You hear a new version. |
| **"skip it"** | It is dropped. |
| **"what's pending"** | It tells you what is waiting. |

Boring or accidental clips never reach you. If a clip shows someone else's kid, a stranger who looks unhappy, or something private on a screen, you get a heads up, and it never posts without your yes.

You can always open your setup page icon and tap **See your queue** to approve by tapping.

---

## If something is not working

| Problem | Fix |
|---|---|
| Setup page says "Missing or wrong token" | Open the private link you saved, or the Home Screen icon. If you lost both, ask Luke for the link. |
| "Connect Instagram" gives an error | Check you accepted the tester invite (Part 2, step 2) and switched to a Creator account. |
| No captures arriving | Glasses in the case for a minute, phone on Wi-Fi with Bluetooth on, then open and close the Meta AI app. Check both automations say **Run Immediately**. |
| Shortcut says the album was not found | Open Photos, tap **Albums**, and find the album your glasses photos are in. Use that exact name in step 5 of Part 3. |
| Glasses do not read the drafts out | Check Part 4, steps 4 and 5. You can always ask: "Hey Meta, message Pilot on WhatsApp", "what's pending". |
| Nothing after a day of not using it | WhatsApp only lets Pilot message you first within 24 hours of your last message. Send "what's pending" to wake it up. |
| Anything else | Text Luke a screenshot. |
