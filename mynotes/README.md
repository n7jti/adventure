# Alan's Playthrough Notes

# !! SPOILER ALERT !!

## Intro

This is the markdown document that I'm going to use to keep notes as I play through adventure.  I did this while I was still in Jr. High back in the early 80's.  Let's just say it has been a few years since then. But part of my desire to make this repro was to get a chance to play this again.  And so I'm going to take that opportunity. 

IT is Dec 2026 and the AI revolution is changing my world.  For $10/month I can have 1500 AI credits and that is enough to do some remarkable things.  During my Christmas Holiday from my work (I'm a Sr. Manager at General Motors these days working out of the Seattle Innovation Center which is going to open in downtown Seattle in a few weeks) I used my personal GitHub CoPilot subscription to have the clankers write a basic interpreter that could play the Basic version of this game written from teh PDP-11 back in the 70's.  I gave them a walkthrough and in a copule of hours a day over a few days I was able to coax the AI to get it working well enough to use the walk-through to score all 350 points that this game is supopsed to be able to earn.  

I got excited about this little adventure reding a post to the Microsoft Old Timer's group on facebook.  I happen to be a 21 year alum of MSFT.  Dave Plumber, who I don't know personally but he's clearly only one step removed as I see him commenting on friends posts etc, posted about finding the source code for a snoopy calendar that would run on his PDP-11 and talking about David Ahl's Games' books.  And suddenly I was a kid again, sneaking time on the main-frame in the UC Davis Lab while I spent a few weeks with a teacher/friend playing on the computer where she was a grad student. Anyway, you can catch Dave's video on the topic here:  https://youtu.be/p5TtlWaNmyw. 

As I've started to play through I keep finding bugs.  Most in my intepreter but occasionally some in the BAS code itself.  I'll make notes here on what I find in case any one is intersted.  But I think the most important thing I want to capture here is a map.  And I think a Mermaid diagram is the way to do it.  I'll keep this updated as I venture around. 


```mermaid
---
config:
  layout: elk
---
flowchart TD

subgraph Z1[forest]
    direction LR

    F1("house:<br/>Keys, Lamp, Food, Bottle + Water")
    F2("End Of Road")
    F3("Hill In Road")
    F4("Valley")
    F5("Slit In Stream")
    F6("Grate")

    F1 --> |W, OUT| F2
    F2 --> |E, IN| F1
    F2 --> |W, DOWNSTREAM| F3
    F3 --> |E| F2
    F2 --> |S| F4
    F4 --> |N| F2
    F4 --> |S| F5
    F5 --> |N| F4
    F5 --> |S| F6
    F6 --> |N| F5
end

subgraph Z2[Below Grate]
    direction LR

    G1("below the grate")
    G2("cobble crawl")
    G3("debris room<br/>rod")
    G4("sloping canyon")
    G5("bird chamber<br/>bird")
    G6("top of pit")

    G1 --> |W| G2
    G2 --> |E| G1
    G2 --> |W| G3
    G3 --> |E| G2
    G3 --> |W| G4
    G4 --> |E| G3
    G4 --> |W| G5
    G5 --> |E| G4
    G5 --> |W| G6
    G6 --> |E| G5
end

subgraph Z3[Below Pit]
    direction LR

    P1("Hall of Mists")
    P2("east bank of fissure")

    P1 --> |W| P2
    P2 --> |E| P1
end

F1 <-.-> |xyzzy| G3
P1 --> |U| G6
F6 --> |D| G1
G6 --> |D| P1

```
