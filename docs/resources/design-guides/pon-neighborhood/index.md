# Designing a PON for a neighborhood

This guide designs the fiber network that brings broadband to a small town: 500 homes and
businesses, served from one central office over glass that takes no power along the way. It starts
with the ideas and vocabulary, designs the network from the exchange to the front door, and ends
with the tests, the addresses and the list of cords to order. Every number is worked out by code you
can run, and every map, diagram and schedule is drawn by it.

![How the network is nested: a terminal of up to 6 homes, a splitter of up to 27, a serving area of about 125 around one hub, and a neighborhood of four hubs and 500 homes](images/network-levels.svg)

## Who it is for

Outside plant, network and cabling designers who are meeting passive optical networks for the first
time, and anyone who has to review a design made by others. You don't need another guide first:
everything it relies on is explained here. To run the code, [install
ictdesign](../../../intro/install.md); the pages also read well without it.

## The design at a glance

| What | The neighborhood | Where it is worked out |
| --- | --- | --- |
| Homes and businesses | 500, in four serving areas | [The serving area](serving-area.md) |
| Technology | XGS-PON, 10 Gb/s in each direction on every splitter | [Fundamentals](fundamentals.md) |
| Splitters | 20 of 1:32, five in each hub | [The serving area](serving-area.md) |
| Terminals | 108, each for up to six homes | [The network on the streets](network.md) |
| Cable | 11 km of feeder and distribution, 22 km of drops | [The network on the streets](network.md) |
| Loss, at worst | 25.7 dB downstream, of 29 dB allowed | [The loss budget](loss-budget.md) |
| Attenuators | 1 dB on every port | [The loss budget](loss-budget.md) |
| Poles, if aerial | 289, with 303 spans | [Poles or ducts](outside-plant.md) |
| Addresses | IPv4 and IPv6 for every host | [Speeds and addresses](addresses.md) |
| Cords | Eight part numbers | [Cables, cords and their catalog](cabling.md) |

## Contents

1. [PON fundamentals](fundamentals.md): what a passive optical network is, and how homes share a
   fiber.
    - [The key components](components.md): what each part does, from the OLT to the ONT.
    - [The serving area](serving-area.md): the block that a network of any size is built from.
2. [The network on the streets](network.md): terminals, hubs and cables, routed and drawn.
3. [The loss budget](loss-budget.md): how much light is lost, and why too little loss is a problem.
4. [The hub and the splices](hub.md): what is in the cabinet, and which fiber joins which.
5. [Poles or ducts](outside-plant.md): the same network in the air and under the ground.
6. [Speeds and addresses](addresses.md): what each home gets, in IPv4 and IPv6.
7. [Testing](testing.md): what the instruments should read before a customer is connected.
8. [Cables, cords and their catalog](cabling.md): what to order, [as a
   PDF](files/pon-cable-catalog.pdf).
9. [From one neighborhood to a town](scaling.md): what repeats, how far it reaches, and what to
   decide on day one.

## What it is based on

- ITU-T [G.9807.1](https://www.itu.int/rec/T-REC-G.9807.1), for XGS-PON, and
  [G.671](https://www.itu.int/rec/T-REC-G.671), for the loss of splitters. Both are free to read.
- The library's planning values for everything else: splices, connectors, cable sizes, spare
  capacity and spans.

The town is made up, so that no real address appears here. Where the guide makes a choice of its
own, it says so. Use the owner's standards, the data sheets of the parts you buy and a survey of the
real streets: this is a worked example, not a construction document.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The town in it is fictional.
