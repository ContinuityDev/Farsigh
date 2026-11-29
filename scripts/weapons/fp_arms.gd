class_name FpArms
extends RefCounted
## First-person sleeves and gloves. Shoulders stay fixed in camera space.
## Two-bone IK puts the wrists on the gun. Finger curls are authored per grip
## (trigger finger, handguard cup, pistol, mag, shell, bow) instead of a
## single fist. The mesh is bound with bone +Y along the limb and bone +Z
## toward the back of the hand, so a grip is a rotation around local X.


const ARMS_SCENE := preload("res://assets/weapons/cc0/fp_view_arms.glb")
const BODY_SCALE := 1.0
# The forearm comes up from below the frame. The hand has to fold forward
# onto the grip, which is well past a real wrist's range. Honour the authored
# aim unless the joint would fold back on itself.
const WRIST_BEND_MAX := 2.2

# Camera space: +X right, +Y up, -Z forward. Shoulders sit well below the
# frame, almost under the hands, so the forearm leaves through the bottom
# edge and only the glove around the grip stays in view.
# Right shoulder stays past the bottom-right corner so the firing hand
# never enters. The left shoulder is under the support hand, so only the
# glove and a short cuff show.
const SHOULDER_R := Vector3(0.42, -0.92, -0.08)
const SHOULDER_L := Vector3(0.12, -0.82, -0.30)
const SHOULDER_R_ADS := Vector3(0.48, -0.98, -0.06)
const SHOULDER_L_ADS := Vector3(0.00, -0.78, -0.16)

# Bend the elbow down. A little lateral bias tucks it instead of locking the arm straight.
const BEND_R := Vector3(0.18, -1.0, 0.05)
const BEND_L := Vector3(-0.22, -1.0, 0.04)
const BEND_R_ADS := Vector3(0.20, -1.0, 0.0)
const BEND_L_ADS := Vector3(-0.20, -1.0, 0.0)

# Sleeve roll. Both bones share this hint so the tartan does not twist at the elbow.
const DORSAL_R := Vector3(0.20, 0.45, 0.85)
const DORSAL_L := Vector3(-0.20, 0.45, 0.85)


static func attach(host: Node3D) -> Skeleton3D:
	var rig := ARMS_SCENE.instantiate()
	rig.name = "FPArms"
	host.add_child(rig)
	var skel := rig.find_child("Skeleton3D", true, false) as Skeleton3D
	var mesh := rig.find_child("arms_mesh", true, false) as MeshInstance3D
	if skel == null:
		return null
	var arms := skel.get_parent() as Node3D
	if arms != null:
		arms.scale = Vector3.ONE * BODY_SCALE
	if mesh:
		mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mesh.extra_cull_margin = 8.0
		mesh.custom_aabb = AABB(Vector3(-2.5, -2.5, -2.5), Vector3(5, 5, 5))
		for s in mesh.mesh.get_surface_count():
			var mat := mesh.get_active_material(s)
			if mat == null:
				mat = mesh.mesh.surface_get_material(s)
			if mat is BaseMaterial3D:
				var copy := (mat as BaseMaterial3D).duplicate()
				copy.cull_mode = BaseMaterial3D.CULL_DISABLED
				mesh.set_surface_override_material(s, copy)
	return skel


static func solve(skel: Skeleton3D, gun: Node3D, camera: Node3D, right_local: Vector3, left_local: Vector3, ads: float, style: String, left_pose: String = "") -> void:
	if skel == null or gun == null or camera == null:
		return
	var u := clampf(ads, 0.0, 1.0)
	var to_gun := gun.global_transform.affine_inverse()
	var hip_r := _hip_shoulder("r", style)
	var hip_l := _hip_shoulder("l", style)
	var sh_r := _to_skel(to_gun, camera, hip_r.lerp(SHOULDER_R_ADS, u))
	var sh_l := _to_skel(to_gun, camera, hip_l.lerp(SHOULDER_L_ADS, u))
	var reloading := left_pose != ""
	# A reload brings the forearms up into frame. The hip shoulders sit so far
	# below the gun that the wrist clamp drags the hand off the magazine.
	if reloading:
		if style == "pistol":
			sh_r = _to_skel(to_gun, camera, Vector3(0.08, -0.40, -0.22))
			sh_l = _to_skel(to_gun, camera, Vector3(-0.08, -0.38, -0.22))
		elif style != "bow" and style != "knife" and style != "melee" and style != "bat" and style != "throw":
			sh_r = _to_skel(to_gun, camera, Vector3(0.16, -0.46, -0.24))
			sh_l = _to_skel(to_gun, camera, Vector3(-0.04, -0.40, -0.26))
	var wr_r := _clamp_reach(skel, "r", sh_r, right_local / BODY_SCALE)
	var wr_l := _clamp_reach(skel, "l", sh_l, left_local / BODY_SCALE)
	# Long guns: the firing hand is cropped off the bottom-right. The support
	# hand stays on the handguard. A reload brings both wrists back onto the gun.
	var nudge_r := Vector3(0.004, -0.012, 0.006)
	var nudge_l := Vector3(0.000, -0.008, 0.004)
	if style == "pistol":
		nudge_r = Vector3(0.000, -0.006, 0.004)
		nudge_l = Vector3(0.004, -0.004, 0.000)
	elif style != "bow" and style != "knife" and style != "melee" and style != "bat" and style != "throw":
		if reloading:
			# Both hands come back onto the gun and toward the camera.
			nudge_r = Vector3(-0.04, 0.05, 0.04)
			nudge_l = Vector3(0.00, 0.04, 0.07)
		elif u > 0.45:
			nudge_r = Vector3(0.10, -0.14, 0.000)
			nudge_l = Vector3(0.006, -0.018, 0.016)
		else:
			nudge_r = Vector3(0.12, -0.16, 0.020)
			nudge_l = Vector3(0.008, -0.022, 0.018)
	wr_r = _clamp_reach(skel, "r", sh_r, wr_r + _cam_nudge(gun, camera, nudge_r))
	wr_l = _clamp_reach(skel, "l", sh_l, wr_l + _cam_nudge(gun, camera, nudge_l))
	if style == "throw" or style == "knife" or style == "melee":
		wr_l = _clamp_reach(skel, "l", sh_l, _to_skel(to_gun, camera, Vector3(-0.16, -0.62, -0.30)))
	var pole_basis := gun.global_transform.basis.orthonormalized().inverse() * camera.global_transform.basis
	var bend_r: Vector3 = pole_basis * BEND_R.lerp(BEND_R_ADS, u)
	var bend_l: Vector3 = pole_basis * BEND_L.lerp(BEND_L_ADS, u)
	var dorsal_r: Vector3 = pole_basis * DORSAL_R
	var dorsal_l: Vector3 = pole_basis * DORSAL_L
	var right_curl := _right_curl(style)
	var left_curl := _left_curl(style, left_pose)
	# Directions are in gun space: -Z is the muzzle, +Y is up, +X is to the right.
	# The index runs along the trigger guard; the palm faces into the grip so
	# the other fingers close around its front. This stays on the gun in ADS.
	var finger_r := _right_finger(style)
	var palm_r := _right_palm(style)
	var finger_l := _left_finger(style, left_pose)
	var palm_l := _left_palm(style, left_pose)
	var roll_l := 0.0
	if not reloading and style != "pistol" and style != "bow" and style != "bat" and style != "knife" and style != "melee" and style != "throw":
		# Lay the support thumb along the barrel instead of straight up.
		roll_l = 1.15
	_pose_arm(skel, "r", sh_r, wr_r, finger_r, palm_r, bend_r, dorsal_r, right_curl, 0.0)
	_pose_arm(skel, "l", sh_l, wr_l, finger_l, palm_l, bend_l, dorsal_l, left_curl, roll_l)
	skel.force_update_all_bone_transforms()


static func right_offset(style: String) -> Vector3:
	match style:
		"pistol":
			return Vector3(0.006, -0.020, 0.004)
		"bow":
			return Vector3(0.016, -0.028, 0.006)
		"knife", "melee", "bat":
			return Vector3(0.010, -0.018, 0.012)
		"throw":
			return Vector3(0.000, -0.012, 0.000)
		_:
			# Just outside the pistol grip, slightly toward the stock, so the
			# palm wraps the handle and the index can lie on the guard.
			return Vector3(0.022, -0.004, 0.016)


static func left_offset(style: String) -> Vector3:
	match style:
		"pistol":
			# Stacked on the firing hand so the two gloves read as one fist.
			return Vector3(-0.008, -0.018, 0.010)
		"bow":
			return Vector3(0.000, -0.006, 0.012)
		"bat":
			return Vector3(0.000, -0.016, 0.018)
		"knife", "melee", "throw":
			return Vector3.ZERO
		_:
			# Under the handguard, a little toward the camera so the glove shows below the barrel.
			return Vector3(0.016, -0.030, 0.012)


static func _hip_shoulder(side: String, style: String) -> Vector3:
	# Pistol hip shows one fist at the bottom edge. The shoulder still stays
	# below the frame so the sleeve itself does not enter.
	if style == "pistol":
		return Vector3(0.08, -0.62, -0.16) if side == "r" else Vector3(-0.02, -0.64, -0.16)
	if style == "throw" or style == "knife" or style == "melee":
		return Vector3(0.16, -0.55, -0.18) if side == "r" else Vector3(-0.20, -0.72, -0.16)
	if style == "bow":
		return Vector3(0.14, -0.58, -0.16) if side == "r" else Vector3(-0.16, -0.62, -0.16)
	return SHOULDER_R if side == "r" else SHOULDER_L


static func _from_cam(gun: Node3D, camera: Node3D, cam_dir: Vector3) -> Vector3:
	return (gun.global_transform.basis.inverse() * (camera.global_transform.basis * cam_dir)).normalized()


static func _cam_nudge(gun: Node3D, camera: Node3D, cam_offset: Vector3) -> Vector3:
	return gun.global_transform.basis.inverse() * (camera.global_transform.basis * cam_offset)


static func _to_skel(to_gun: Transform3D, camera: Node3D, cam_point: Vector3) -> Vector3:
	return (to_gun * (camera.global_transform * cam_point)) / BODY_SCALE


static func _clamp_reach(skel: Skeleton3D, side: String, shoulder: Vector3, wrist: Vector3) -> Vector3:
	var lens := _lengths(skel, side)
	var upper_len: float = lens.x
	var fore_len: float = lens.y
	var delta := wrist - shoulder
	var dist := delta.length()
	if dist < 0.0001:
		return wrist
	var reach := upper_len + fore_len - 0.004
	var minimum := absf(upper_len - fore_len) + 0.02
	if dist > reach:
		return shoulder + delta * (reach / dist)
	if dist < minimum:
		return shoulder + delta * (minimum / dist)
	return wrist


static func _lengths(skel: Skeleton3D, side: String) -> Vector2:
	var upper := skel.find_bone("bicep." + side)
	var fore := skel.find_bone("forearm." + side)
	var wrist := skel.find_bone("wrist." + side)
	if upper < 0 or fore < 0 or wrist < 0:
		return Vector2(0.34, 0.32)
	var upper_len := skel.get_bone_global_rest(upper).origin.distance_to(skel.get_bone_global_rest(fore).origin)
	var fore_len := skel.get_bone_global_rest(fore).origin.distance_to(skel.get_bone_global_rest(wrist).origin)
	return Vector2(upper_len, fore_len)


static func _right_curl(style: String) -> String:
	match style:
		"pistol":
			return "pistol"
		"knife", "melee", "bat", "throw":
			return "fist"
		"bow":
			return "bow_grip"
		_:
			return "trigger"


static func _left_curl(style: String, left_pose: String) -> String:
	if left_pose == "mag":
		return "mag"
	if left_pose == "shell" or left_pose == "arrow":
		return "pinch"
	match style:
		"pistol":
			return "pistol_support"
		"bow":
			return "pinch"
		"bat":
			return "fist"
		"knife", "melee", "throw":
			return "relaxed"
		"shotgun":
			return "pump"
		_:
			return "cup"


static func _right_finger(style: String) -> Vector3:
	# Where the knuckles point while the index is still nearly straight.
	match style:
		"pistol":
			return Vector3(0.04, -0.42, -0.90)
		"bow":
			return Vector3(-0.55, -0.45, -0.70)
		"knife", "melee", "bat":
			return Vector3(0.05, -0.25, -0.97)
		"throw":
			return Vector3(0.10, -0.75, -0.55)
		_:
			# Down the guard and downward, so the fingers stay under the gun
			# instead of climbing into the middle of the frame.
			return Vector3(0.04, -0.42, -0.91)


static func _right_palm(style: String) -> Vector3:
	match style:
		"pistol":
			return Vector3(-0.96, 0.22, 0.08)
		"bow":
			return Vector3(-0.20, -0.15, 0.96)
		"throw":
			return Vector3(-0.25, 0.35, 0.90)
		_:
			# Into the grip from the right, with a little up so the thumb clears the top.
			return Vector3(-0.92, 0.32, 0.08)


static func _left_finger(style: String, left_pose: String) -> Vector3:
	if left_pose == "mag":
		return Vector3(-0.10, -0.45, -0.88)
	if left_pose == "shell" or left_pose == "arrow":
		return Vector3(0.05, -0.15, -0.98)
	match style:
		"pistol":
			# Same direction as the firing hand so the support glove closes onto it.
			return Vector3(0.04, -0.50, -0.86)
		"bow":
			return Vector3(0.15, -0.10, -0.98)
		"bat":
			return Vector3(-0.05, -0.20, -0.97)
		_:
			# Up the far side of the handguard. Curl closes the fingers onto the wood
			# instead of leaving them stuck out beside the barrel.
			return Vector3(-0.42, 0.78, -0.42)


static func _left_palm(style: String, left_pose: String) -> Vector3:
	if left_pose == "mag":
		return Vector3(0.25, 0.90, 0.30)
	if left_pose == "shell":
		return Vector3(0.35, 0.55, 0.75)
	if left_pose == "arrow":
		return Vector3(-0.15, 0.35, 0.92)
	match style:
		"pistol":
			return Vector3(0.45, 0.78, 0.35)
		"bow":
			return Vector3(-0.85, 0.15, 0.40)
		"bat":
			return Vector3(-0.90, -0.10, 0.35)
		_:
			# Palm up into the barrel, tilted a little toward the camera (the near side).
			return Vector3(0.12, 0.94, 0.28)


static func _curl_table(name: String) -> Dictionary:
	match name:
		"pistol":
			return {
				"index": [0.28, 0.14, 0.08],
				"middle": [1.35, 1.45, 1.00],
				"ring": [1.45, 1.50, 1.05],
				"pinky": [1.45, 1.40, 0.95],
				"thumb": [0.90, 0.70, 0.40],
			}
		"cup", "pump":
			return {
				"index": [1.25, 1.20, 0.85],
				"middle": [1.35, 1.25, 0.90],
				"ring": [1.40, 1.30, 0.92],
				"pinky": [1.35, 1.20, 0.85],
				"thumb": [0.35, 0.22, 0.12],
			}
		"fist":
			return {
				"index": [1.20, 1.40, 0.95],
				"middle": [1.30, 1.50, 1.05],
				"ring": [1.35, 1.55, 1.05],
				"pinky": [1.40, 1.45, 1.00],
				"thumb": [0.70, 0.85, 0.50],
			}
		"mag":
			return {
				"index": [1.00, 1.15, 0.75],
				"middle": [1.10, 1.25, 0.85],
				"ring": [1.15, 1.30, 0.88],
				"pinky": [1.20, 1.25, 0.82],
				"thumb": [0.60, 0.75, 0.42],
			}
		"pinch":
			return {
				"index": [0.65, 0.80, 0.45],
				"middle": [0.70, 0.85, 0.50],
				"ring": [1.05, 0.95, 0.55],
				"pinky": [1.15, 0.95, 0.55],
				"thumb": [0.60, 0.75, 0.40],
			}
		"pistol_support":
			return {
				"index": [1.30, 1.25, 0.90],
				"middle": [1.40, 1.35, 0.95],
				"ring": [1.45, 1.35, 0.95],
				"pinky": [1.40, 1.25, 0.85],
				"thumb": [1.20, 0.95, 0.60],
			}
		"bow_grip":
			return {
				"index": [1.05, 1.15, 0.70],
				"middle": [1.15, 1.25, 0.80],
				"ring": [1.20, 1.30, 0.82],
				"pinky": [1.25, 1.25, 0.75],
				"thumb": [0.55, 0.70, 0.40],
			}
		"relaxed":
			return {
				"index": [0.30, 0.20, 0.12],
				"middle": [0.38, 0.26, 0.14],
				"ring": [0.42, 0.28, 0.15],
				"pinky": [0.48, 0.30, 0.16],
				"thumb": [0.22, 0.28, 0.14],
			}
		_:
			# Rifle trigger hand: index along the guard, the other three closed.
			return {
				"index": [0.22, 0.10, 0.06],
				"middle": [1.35, 1.45, 1.00],
				"ring": [1.45, 1.50, 1.05],
				"pinky": [1.45, 1.45, 1.00],
				"thumb": [1.15, 0.90, 0.50],
			}


static func _pose_arm(skel: Skeleton3D, side: String, shoulder: Vector3, wrist: Vector3, finger_dir: Vector3, palm_dir: Vector3, bend: Vector3, dorsal: Vector3, curl_name: String, roll: float = 0.0) -> void:
	var upper := skel.find_bone("bicep." + side)
	var fore := skel.find_bone("forearm." + side)
	var wrist_b := skel.find_bone("wrist." + side)
	if upper < 0 or fore < 0 or wrist_b < 0:
		return
	var lens := _lengths(skel, side)
	var elbow := _elbow(shoulder, wrist, bend, lens.x, lens.y)
	var upper_dir := elbow - shoulder
	var fore_dir := wrist - elbow
	_aim_bone(skel, upper, shoulder, upper_dir, dorsal)
	_aim_bone(skel, fore, elbow, fore_dir, dorsal)
	var hand := _hand_basis(finger_dir, palm_dir)
	if absf(roll) > 0.001:
		hand = hand * Basis(Vector3.UP, roll)
	hand = _limit_bend(hand, fore_dir, WRIST_BEND_MAX)
	var wrist_xf := Transform3D(hand, wrist)
	skel.set_bone_global_pose_override(wrist_b, wrist_xf, 1.0, true)
	_curl_fingers(skel, side, wrist_xf, _curl_table(curl_name))


static func _aim_bone(skel: Skeleton3D, idx: int, origin: Vector3, dir: Vector3, dorsal: Vector3) -> void:
	if dir.length_squared() < 0.000001:
		return
	var basis := _aim_basis(dir, dorsal)
	skel.set_bone_global_pose_override(idx, Transform3D(basis, origin), 1.0, true)


static func _aim_basis(dir: Vector3, dorsal: Vector3) -> Basis:
	var y := dir.normalized()
	var z := dorsal - y * dorsal.dot(y)
	if z.length_squared() < 0.000001:
		z = y.cross(Vector3.RIGHT)
		if z.length_squared() < 0.000001:
			z = y.cross(Vector3.UP)
	z = z.normalized()
	var x := y.cross(z).normalized()
	z = x.cross(y).normalized()
	return Basis(x, y, z)


static func _hand_basis(finger_dir: Vector3, palm_dir: Vector3) -> Basis:
	var y := finger_dir.normalized()
	if y.length_squared() < 0.0001:
		y = Vector3(0, -1, 0)
	# Palm faces palm_dir, so the back of the hand (bone +Z) faces the other way.
	var z := -palm_dir
	z = z - y * z.dot(y)
	if z.length_squared() < 0.000001:
		z = y.cross(Vector3.RIGHT)
	z = z.normalized()
	var x := y.cross(z).normalized()
	z = x.cross(y).normalized()
	return Basis(x, y, z)


static func _limit_bend(hand: Basis, fore_dir: Vector3, max_ang: float) -> Basis:
	var d := fore_dir.normalized()
	if d.length_squared() < 0.000001:
		return hand
	var full := hand.y.angle_to(d)
	if full <= max_ang or full < 0.001:
		return hand
	var q := Quaternion(hand.y, d)
	if q.get_angle() < 0.001:
		return hand
	return Basis(Quaternion(q.get_axis(), full - max_ang)) * hand


static func _elbow(shoulder: Vector3, target: Vector3, bend: Vector3, upper_len: float, fore_len: float) -> Vector3:
	var to_target := target - shoulder
	var dist := maxf(to_target.length(), 0.0001)
	var dir := to_target / dist
	var cos_a := clampf((dist * dist + upper_len * upper_len - fore_len * fore_len) / (2.0 * dist * upper_len), -1.0, 1.0)
	var sin_a := sqrt(maxf(0.0, 1.0 - cos_a * cos_a))
	var pole_flat := bend - dir * bend.dot(dir)
	if pole_flat.length_squared() < 0.000001:
		pole_flat = dir.cross(Vector3.UP)
	pole_flat = pole_flat.normalized()
	return shoulder + dir * (upper_len * cos_a) + pole_flat * (upper_len * sin_a)


static func _curl_fingers(skel: Skeleton3D, side: String, wrist_g: Transform3D, table: Dictionary) -> void:
	for digit in ["index", "middle", "ring", "pinky", "thumb"]:
		var amounts: Array = table.get(digit, [0.4, 0.4, 0.3])
		var parent_g := wrist_g
		for joint in range(1, 4):
			var amt: float = float(amounts[joint - 1]) if joint - 1 < amounts.size() else 0.4
			# Negative rotation around local +X flexes toward the palm (-Z).
			# Negative rotation about local +X flexes the finger toward the palm (-Z).
			parent_g = _bend(skel, "finger_%s%d.%s" % [digit, joint, side], parent_g, -amt)


static func _bend(skel: Skeleton3D, bone_name: String, parent_g: Transform3D, radians: float) -> Transform3D:
	var idx := skel.find_bone(bone_name)
	if idx < 0:
		return parent_g
	var rest := skel.get_bone_rest(idx)
	# Rotate in the finger's own frame: local +X flexion toward the palm (-Z).
	var local := Transform3D(rest.basis * Basis(Vector3.RIGHT, radians), rest.origin)
	var global := parent_g * local
	skel.set_bone_global_pose_override(idx, global, 1.0, true)
	return global
