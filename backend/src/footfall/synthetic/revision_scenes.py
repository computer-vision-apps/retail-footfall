"""Independent encoded fixtures for the second counting experiment, outside the original sample catalog."""

from footfall.synthetic.scenes import Actor, SceneSpec, Waypoint


def pass_across(actor_id: int, y: float, delay: int, palette: int, *, reverse: bool = False) -> Actor:
    start, end = (1.1, -0.1) if reverse else (-0.1, 1.1)
    return Actor(actor_id, (Waypoint(start, y, delay), Waypoint(end, y, delay + 68)), palette)


def development() -> tuple[SceneSpec, ...]:
    return (
        SceneSpec(
            "dev_grain",
            "Vacant noisy threshold",
            12,
            156,
            27217,
            (),
            width=480,
            height=270,
            noise_sigma=8.5,
            blur_kernel=3,
            split="dev",
        ),
        SceneSpec(
            "dev_neighbors",
            "Two adjacent entries",
            12,
            108,
            27241,
            (pass_across(1, 0.74, 16, 5), pass_across(2, 0.81, 20, 9)),
            width=480,
            height=270,
            expected_in=2,
            split="dev",
        ),
    )


def sealed() -> tuple[SceneSpec, ...]:
    """Challenge scenes authored after the November 27 counting-source freeze."""
    return (
        SceneSpec(
            "sealed_grain_dim",
            "Vacant doorway with grain and slow exposure drift",
            15,
            165,
            39101,
            (),
            width=512,
            height=288,
            noise_sigma=10,
            blur_kernel=3,
            lighting=((0, 0.64), (73, 0.59), (164, 0.67)),
            conditions=("empty", "noise", "illumination"),
            split="sealed",
        ),
        SceneSpec(
            "sealed_grain_flow",
            "Four separated walkers in grain",
            15,
            344,
            39102,
            (
                pass_across(1, 0.69, 25, 42),
                pass_across(2, 0.83, 103, 18, reverse=True),
                pass_across(3, 0.77, 180, 64, reverse=True),
                pass_across(4, 0.86, 255, 15),
            ),
            width=512,
            height=288,
            noise_sigma=9,
            blur_kernel=3,
            expected_in=2,
            expected_out=2,
            conditions=("noise", "blur", "low_resolution"),
            split="sealed",
        ),
        SceneSpec(
            "sealed_paired_passes",
            "Three adjacent pairs in alternating directions",
            12,
            258,
            39103,
            (
                pass_across(1, 0.69, 17, 4),
                pass_across(2, 0.78, 23, 12),
                pass_across(3, 0.77, 98, 19, reverse=True),
                pass_across(4, 0.87, 103, 26, reverse=True),
                pass_across(5, 0.73, 177, 54),
                pass_across(6, 0.85, 183, 68),
            ),
            expected_in=4,
            expected_out=2,
            conditions=("groups", "occlusion"),
            split="sealed",
        ),
        SceneSpec(
            "sealed_aligned_pair",
            "A nearly aligned pair at a depth offset",
            10,
            105,
            39104,
            (pass_across(1, 0.71, 18, 32), pass_across(2, 0.78, 19, 57)),
            width=576,
            height=324,
            expected_in=2,
            conditions=("groups", "occlusion"),
            split="sealed",
        ),
        SceneSpec(
            "sealed_blocked_exit",
            "Two exits, one behind a covered camera",
            12,
            190,
            39105,
            (pass_across(1, 0.77, 20, 29, reverse=True), pass_across(2, 0.84, 105, 11, reverse=True)),
            obstruction=(39, 71),
            expected_out=2,
            conditions=("obstruction",),
            split="sealed",
        ),
    )
