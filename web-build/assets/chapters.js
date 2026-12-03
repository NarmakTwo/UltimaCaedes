(function (global) {
  "use strict";

  global.ULTRAKILL_SHARED_SCENES = ["Bootstrap", "Main Menu"];

  global.ULTRAKILL_CHAPTER_DEFS = [
    {
      id: "prelude",
      type: "campaign",
      title: "PRELUDE",
      lockedTitle: "PRELUDE",
      unlockLevel: 1,
      layers: [
        {
          name: "CALIBRATION",
          isCampaignLayer: false,
          levels: [
            { code: "INTRO", label: "BOOT INTRO", scene: "Intro", levelNum: 0, secrets: 0, challenge: false },
            { code: "TUT", label: "TUTORIAL", scene: "Tutorial", levelNum: 0, secrets: 0, challenge: false }
          ]
        },
        {
          name: "OVERTURE // THE MOUTH OF HELL",
          isCampaignLayer: true,
          levels: [
            { code: "0-1", label: "INTO THE FIRE", scene: "Level 0-1", levelNum: 1, secrets: 5, challenge: true },
            { code: "0-2", label: "THE MEATGRINDER", scene: "Level 0-2", levelNum: 2, secrets: 5, challenge: true },
            { code: "0-3", label: "DOUBLE DOWN", scene: "Level 0-3", levelNum: 3, secrets: 5, challenge: true },
            { code: "0-4", label: "A ONE-MACHINE ARMY", scene: "Level 0-4", levelNum: 4, secrets: 5, challenge: true },
            { code: "0-5", label: "CERBERUS", scene: "Level 0-5", levelNum: 5, secrets: 0, challenge: true }
          ]
        }
      ]
    },
    {
      id: "act1",
      type: "campaign",
      title: "ACT I: INFINITE HYPERDEATH",
      lockedTitle: "ACT I: INFINITE HYPERDEATH",
      unlockLevel: 6,
      layers: [
        {
          name: "LAYER 1 // LIMBO",
          isCampaignLayer: true,
          levels: [
            { code: "1-1", label: "HEART OF THE SUNRISE", scene: "Level 1-1", levelNum: 6, secrets: 5, challenge: true },
            { code: "1-2", label: "THE BURNING WORLD", scene: "Level 1-2", levelNum: 7, secrets: 5, challenge: true },
            { code: "1-3", label: "HALLS OF SACRED REMAINS", scene: "Level 1-3", levelNum: 8, secrets: 5, challenge: true },
            { code: "1-4", label: "CLAIR DE LUNE", scene: "Level 1-4", levelNum: 9, secrets: 0, challenge: true }
          ]
        },
        {
          name: "LAYER 2 // LUST",
          isCampaignLayer: true,
          levels: [
            { code: "2-1", label: "BRIDGEBURNER", scene: "Level 2-1", levelNum: 10, secrets: 5, challenge: true },
            { code: "2-2", label: "DEATH AT 20,000 VOLTS", scene: "Level 2-2", levelNum: 11, secrets: 5, challenge: true },
            { code: "2-3", label: "SHEER HEART ATTACK", scene: "Level 2-3", levelNum: 12, secrets: 5, challenge: true },
            { code: "2-4", label: "COURT OF THE CORPSE KING", scene: "Level 2-4", levelNum: 13, secrets: 0, challenge: true }
          ]
        },
        {
          name: "LAYER 3 // GLUTTONY",
          isCampaignLayer: true,
          levels: [
            { code: "3-1", label: "BELLY OF THE BEAST", scene: "Level 3-1", levelNum: 14, secrets: 5, challenge: true },
            { code: "3-2", label: "IN THE FLESH", scene: "Level 3-2", levelNum: 15, secrets: 0, challenge: true }
          ]
        }
      ]
    },
    {
      id: "act2",
      type: "campaign",
      title: "ACT II: IMPERFECT HATRED",
      lockedTitle: "ACT II: IMPERFECT HATRED",
      unlockLevel: 16,
      layers: [
        {
          name: "INTERMISSION I",
          isCampaignLayer: false,
          levels: [
            { code: "INT-1", label: "INTERMISSION I", scene: "Intermission1", levelNum: 0, secrets: 0, challenge: false }
          ]
        },
        {
          name: "LAYER 4 // GREED",
          isCampaignLayer: true,
          levels: [
            { code: "4-1", label: "SLAVES TO POWER", scene: "Level 4-1", levelNum: 16, secrets: 5, challenge: true },
            { code: "4-2", label: "GOD DAMN THE SUN", scene: "Level 4-2", levelNum: 17, secrets: 5, challenge: true },
            { code: "4-3", label: "A SHOT IN THE DARK", scene: "Level 4-3", levelNum: 18, secrets: 5, challenge: true },
            { code: "4-4", label: "CLAIR DE SOLEIL", scene: "Level 4-4", levelNum: 19, secrets: 0, challenge: true }
          ]
        },
        {
          name: "LAYER 5 // WRATH",
          isCampaignLayer: true,
          levels: [
            { code: "5-1", label: "IN THE WAKE OF POSEIDON", scene: "Level 5-1", levelNum: 20, secrets: 5, challenge: true },
            { code: "5-2", label: "WAVES OF THE STARLESS SEA", scene: "Level 5-2", levelNum: 21, secrets: 5, challenge: true },
            { code: "5-3", label: "SHIP OF FOOLS", scene: "Level 5-3", levelNum: 22, secrets: 5, challenge: true },
            { code: "5-4", label: "LEVIATHAN", scene: "Level 5-4", levelNum: 23, secrets: 0, challenge: true }
          ]
        },
        {
          name: "LAYER 6 // HERESY",
          isCampaignLayer: true,
          levels: [
            { code: "6-1", label: "CRY FOR THE WEEPER", scene: "Level 6-1", levelNum: 24, secrets: 5, challenge: true },
            { code: "6-2", label: "AESTHETICS OF HATE", scene: "Level 6-2", levelNum: 25, secrets: 0, challenge: true }
          ]
        }
      ]
    },
    {
      id: "act3",
      type: "campaign",
      title: "ACT III: GODFIST SUICIDE",
      lockedTitle: "ACT III: ???",
      unlockLevel: 26,
      layers: [
        {
          name: "INTERMISSION II",
          isCampaignLayer: false,
          levels: [
            { code: "INT-2", label: "INTERMISSION II", scene: "Intermission2", levelNum: 0, secrets: 0, challenge: false }
          ]
        },
        {
          name: "LAYER 7 // VIOLENCE",
          isCampaignLayer: true,
          levels: [
            { code: "7-1", label: "GARDEN OF FORKING PATHS", scene: "Level 7-1", levelNum: 26, secrets: 5, challenge: true },
            { code: "7-2", label: "LIGHT UP THE NIGHT", scene: "Level 7-2", levelNum: 27, secrets: 5, challenge: true },
            { code: "7-3", label: "NO SOUND, NO MEMORY", scene: "Level 7-3", levelNum: 28, secrets: 5, challenge: true },
            { code: "7-4", label: "...LIKE ANTENNAS TO HEAVEN", scene: "Level 7-4", levelNum: 29, secrets: 0, challenge: true }
          ]
        },
        {
          name: "LAYER 8 // FRAUD",
          isCampaignLayer: true,
          levels: [
            { code: "8-1", label: "HURTBREAK WONDERLAND", scene: "Level 8-1", levelNum: 30, secrets: 5, challenge: true },
            { code: "8-2", label: "THROUGH THE MIRROR", scene: "Level 8-2", levelNum: 31, secrets: 5, challenge: true },
            { code: "8-3", label: "DISINTEGRATION LOOP", scene: "Level 8-3", levelNum: 32, secrets: 5, challenge: true },
            { code: "8-4", label: "FINAL FLIGHT", scene: "Level 8-4", levelNum: 33, secrets: 0, challenge: true }
          ]
        }
      ]
    },
    {
      id: "secrets",
      type: "sanctums",
      title: "PRIME // ENCORE // SECRETS",
      lockedTitle: "PRIME // ENCORE // SECRETS",
      unlockLevel: 1,
      layers: [
        {
          name: "PRIME SANCTUMS",
          isCampaignLayer: true,
          levels: [
            { code: "P-1", label: "SOUL SURVIVOR", scene: "Level P-1", levelNum: 666, primeIndex: 1, secrets: 0, challenge: false },
            { code: "P-2", label: "WAIT OF THE WORLD", scene: "Level P-2", levelNum: 667, primeIndex: 2, secrets: 0, challenge: false }
          ]
        },
        {
          name: "ENCORE",
          isCampaignLayer: true,
          levels: [
            { code: "0-E", label: "THIS HEAT, AN EVIL HEAT", scene: "Level 0-E", levelNum: 100, encoreIndex: 1, secrets: 0, challenge: false },
            { code: "1-E", label: "...THEN FELL THE ASHES", scene: "Level 1-E", levelNum: 101, encoreIndex: 2, secrets: 0, challenge: false }
          ]
        },
        {
          name: "SECRET MISSIONS & MUSEUM",
          isCampaignLayer: false,
          levels: [
            { code: "0-S", label: "SOMETHING WICKED", scene: "Level 0-S", secretIndex: 0, levelNum: 0, secrets: 0, challenge: false },
            { code: "1-S", label: "THE WITLESS", scene: "Level 1-S", secretIndex: 1, levelNum: 0, secrets: 0, challenge: false },
            { code: "2-S", label: "ALL-IMPERFECT LOVE SONG", scene: "Level 2-S", secretIndex: 2, levelNum: 0, secrets: 0, challenge: false },
            { code: "4-S", label: "CLASH OF THE BRANDICOOT", scene: "Level 4-S", secretIndex: 4, levelNum: 0, secrets: 0, challenge: false },
            { code: "5-S", label: "I ONLY SAY MORNING", scene: "Level 5-S", secretIndex: 5, levelNum: 0, secrets: 0, challenge: false },
            { code: "7-S", label: "HELL BATH NO FURY", scene: "Level 7-S", secretIndex: 7, levelNum: 0, secrets: 0, challenge: false },
            { code: "MUSEUM", label: "DEV MUSEUM", scene: "CreditsMuseum2", levelNum: 0, secrets: 0, challenge: false }
          ]
        }
      ]
    }
  ];
})(typeof self !== "undefined" ? self : window);
