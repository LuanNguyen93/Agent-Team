# What makes a design good

## Working definition

A design is beautiful when its audience can grasp its order easily, finds enough
in it to reward attention, and sees that it belongs to this subject and purpose.

This is a synthesis. Ease and interest have empirical support; belonging to the
subject is practitioner judgement. The evidence is about quick liking ratings,
not profound beauty.

## Principles

The label in brackets says how far to trust the claim.

### 1. Legibility of form [strong in the lab, moderate for UI]
- **Claim:** liking follows ease of processing: contrast, good form, prototypicality (Reber, Schwarz, Winkielman 2004).
- **Do:** make grouping, figure and ground, and reading order obvious before styling.

### 2. Simple is not the same as easy [moderate]
- **Claim:** simplicity does not guarantee ease of processing; interest is a second route to liking (Graf and Landwehr 2015).
- **Do:** keep detail that helps parsing or rewards a second look.

### 3. Unity in variety [moderate]
- **Claim:** unity and variety both raise appreciation while suppressing each other, and unity dominates (Post, Blijlevens, Hekkert 2016).
- **Do:** fix a few shared traits (grid, type, one shape logic), then vary scale, density and rhythm inside them.

### 4. Typical and novel together [moderate]
- **Claim:** liking draws on typicality and novelty together, the MAYA principle (Hekkert, Snelders, van Wieringen 2003; Thurgood, Hekkert, Blijlevens 2014).
- **Do:** keep structure and controls conventional; put novelty in type, colour, imagery and composition.

### 5. Calm first view [moderate; the idea of a best middle level of complexity (the inverted U) is contested]
- **Claim:** on company websites seen for 17-50 ms, low complexity with high prototypicality was rated best (Tuch et al. 2012).
- **Do:** keep the first view calm and recognisable; do not chase an "optimal complexity".

### 6. First impression is fast [moderate]
- **Claim:** viewers form a visual judgement very quickly (Lindgaard et al. 2006).
- **Do:** judge a thumbnail or a blurred screenshot, not the code.

### 7. Beautiful is not usable [contested]
- **Claim:** the link between perceived beauty and usability is disputed (Tractinsky, Katz, Ikar 2000 against Tuch et al. 2012).
- **Do:** test usability separately; never infer one from the other.

### 8. Two aesthetics [moderate]
- **Claim:** people perceive a classical kind (orderly, clear) and an expressive kind (original) (Lavie and Tractinsky 2004).
- **Do:** set the mix for each product.

### 9. Concept and fit before style [practitioner consensus]
- **Claim:** design starts from the meaning of the subject (Vignelli).
- **Do:** write one sentence of point of view tied to subject and audience; derive type, colour and layout from it.

### 10. Hierarchy, contrast, restraint [practitioner consensus]
- **Claim:** practitioners hold that clear order and restraint make a design work (Rams, Bringhurst).
- **Do:** make one thing clearly dominant; choose type for this content; remove what serves neither.

### 11. Colour is contextual and associative [contested]
- **Claim:** a colour's effect depends on its surroundings and associations, with little shared preference across cultures (Albers; Palmer and Schloss 2010; Taylor et al. 2013).
- **Do:** take colour from the subject's world and check it on the rendered screen. Assume no universal palette. The "60-30-10" split has no traceable origin or test, so do not present it as a rule.

### 12. Audience changes the answer [strong that the variation exists]
- **Claim:** preference differs between groups of viewers (Reinecke and Gajos 2014, about 40,000 people).
- **Do:** name the audience in the brief.

## Why generated output converges

Safe choices dominate training data, so a model drifts to them. Told to avoid
its old defaults, it settles on new ones. Anthropic calls this distributional
convergence (2025). Related evidence from writing, not design: AI help made
stories individually better and collectively more alike (Doshi and Hauser 2024).

## Why a process and not rules

A fixed set of visual rules is one more default: every product that follows it
looks the same, and a better set of rules has the same fault. So the method
fixes the floors and the order of work, and leaves the look to the subject.

Making several prototypes in parallel produced better and more diverse results
for human designers (Dow et al. 2010). Whether that transfers to agents is
untested.

## Honest limits

- Taste varies by person and by culture; agreement is strong for some kinds of image and weak for others (Vessel and Rubin 2010).
- Expert taste differs from users' taste. Your own critique does not stand in for the audience.
- There is no evidence yet that this process improves agent output. It is a hypothesis, to be checked by comparing results before and after.

## Sources

Author and year, with the title for the works that have one listed here.

Reber, Schwarz, Winkielman 2004; Tuch et al. 2012; Thurgood, Hekkert, Blijlevens
2014; Hekkert, Snelders, van Wieringen 2003; Post, Blijlevens, Hekkert 2016; Graf
and Landwehr 2015; Lindgaard et al. 2006; Tractinsky, Katz, Ikar 2000; Lavie and
Tractinsky 2004; Dow et al. 2010; Vignelli, *The Vignelli Canon*; Palmer and
Schloss 2010; Taylor et al. 2013; Reinecke and Gajos 2014; Vessel and Rubin 2010;
Doshi and Hauser 2024; Anthropic 2025, *Improving frontend design through skills*.
