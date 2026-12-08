"""Start an isolated HA preview inside Docker; writes only inside the container."""

import os
from pathlib import Path

CONFIG = """
homeassistant:
  name: Follow Up local test
  latitude: 55.6761
  longitude: 12.5683
  elevation: 0
  country: DK
  language: da
  time_zone: Europe/Copenhagen
  unit_system: metric
frontend:
config:
http:
api:
onboarding:
person:
system_health:
persistent_notification:
input_boolean:
  follow_up_test_light:
    name: Follow Up testlys
    icon: mdi:lightbulb
  follow_up_test_pir:
    name: Follow Up test-PIR
    icon: mdi:motion-sensor
input_button:
  follow_up_test:
    name: Start Follow Up test
automation:
  - id: follow_up_local_pir_demo
    alias: Follow Up — PIR test
    mode: restart
    triggers:
      - trigger: state
        entity_id: input_button.follow_up_test
    actions:
      - action: input_boolean.turn_on
        target:
          entity_id: input_boolean.follow_up_test_light
      - wait_for_trigger:
          - trigger: state
            entity_id: input_boolean.follow_up_test_pir
            to: 'off'
            for:
              seconds: 5
      - delay: '00:00:10'
      - action: input_boolean.turn_off
        target:
          entity_id: input_boolean.follow_up_test_light
  - id: follow_up_local_time_demo
    alias: Follow Up — kl. 22 test
    triggers:
      - trigger: time
        at: '22:00:00'
    actions:
      - action: input_boolean.turn_off
        target:
          entity_id: input_boolean.follow_up_test_light
"""

if __name__ == "__main__":
    Path("/config/configuration.yaml").write_text(CONFIG, encoding="utf-8")
    os.execvp("python", ["python", "-m", "homeassistant", "--config", "/config"])
