import { describe, expect, it } from 'vitest';
import fixture from './__fixtures__/default-project.json';
import { deriveProjectFiles } from './files';
import {
  robotfileYamlFromHeader,
  serializeRobotfileDocument,
  validateRobotfileYaml,
} from './robotfileYaml';

// The firmware package is built server-side (app/firmware_package.py) for both
// the catalog boilerplate and the simulator export. This fixture pins the files
// of a new simulator project so the two sides cannot drift apart.
describe('firmware package parity with the backend', () => {
  it('derives the same project files as default_project_files()', () => {
    const files = deriveProjectFiles(
      fixture.templateCode,
      fixture.hardware,
      fixture.firmwareVersion,
    );
    expect(files).toEqual(fixture.files);
  });

  it('accepts the package robotfile.yaml as the same RobotFile as robotfile.h', () => {
    const state = robotfileYamlFromHeader(fixture.files['robotfile.h']);
    expect(state.error).toBeNull();
    const validation = validateRobotfileYaml(fixture.robotfileYaml);
    expect(validation.valid).toBe(true);
    if (validation.valid) {
      expect(serializeRobotfileDocument(validation.document)).toBe(state.yaml);
    }
  });
});
